"""The daily pipeline: collect, filter, shortlist, read, judge, pick, report.

Steps that need judgement (is this relevant? what is it for?) go to the LLM.
Steps that need facts (stars, licence, age, last push) stay deterministic, so the
report never claims a repo is safe because a model said so.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from .llm import keyword_judge

# Repos whose name or description contains these are dropped before any other step.
BLOCK_WORDS = {
    "adult": ["hentai", "porn", "nsfw", "成人", "uncensored"],
    "attack": ["exploit", "malware", "ransomware", "phishing", "stealer", "ddos", "keylogger",
               "crack", " rat ", "botnet"],
}


@dataclass
class Config:
    interests: list[str]
    keywords: list[str]
    new_repo_days: int = 7
    shortlist: int = 12
    picks: int = 5
    dedupe_days: int = 7
    report_dir: Path = Path("reports")
    state_file: Path = Path("state/seen.json")


@dataclass
class RunResult:
    date: dt.date
    picks: list[dict]
    others: list[dict]
    n_candidates: int
    llm_name: str
    errors: list[str] = field(default_factory=list)


def blocked(cand: dict) -> list[str]:
    text = f" {cand['repo']} {cand.get('description', '')} ".lower()
    return [kind for kind, words in BLOCK_WORDS.items() if any(w in text for w in words)]


def days_between(start: str | None, today: dt.date) -> int | None:
    if not start:
        return None
    return (today - dt.date.fromisoformat(start)).days


def momentum(cand: dict, today: dt.date) -> float:
    """Stars per day: today's gain for trending repos, average since creation for new ones."""
    if cand.get("stars_gained"):
        return float(cand["stars_gained"])
    age = days_between(cand.get("created"), today)
    if age is None:
        return 0.0
    return (cand.get("stars") or 0) / max(age, 1)


def health_notes(cand: dict, today: dt.date) -> tuple[list[str], list[str]]:
    """Facts for the report's check line: (good signs, warnings)."""
    good, warn = [], []
    lic = cand.get("license")
    if lic and lic not in ("NOASSERTION", "NONE"):
        good.append(f"授權 {lic}")
    else:
        warn.append("沒有標準授權條款，商用前要確認")
    pushed = days_between(cand.get("pushed"), today)
    if pushed is not None:
        if pushed > 180:
            warn.append(f"已 {pushed} 天沒更新")
        else:
            good.append("最近有更新" if pushed <= 7 else f"{pushed} 天前更新")
    age = days_between(cand.get("created"), today)
    stars, forks = cand.get("stars") or 0, cand.get("forks") or 0
    if age is not None and age <= 7:
        warn.append(f"才建立 {age} 天，還沒經過時間考驗")
    if stars >= 1000 and forks / stars < 0.02:
        warn.append("星數很多但 fork 很少，留意刷星")
    if cand.get("archived"):
        warn.append("已封存，不再維護")
    return good, warn


def load_seen(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_seen(path: Path, seen: dict[str, str], today: dt.date, keep_days: int = 60) -> None:
    cutoff = (today - dt.timedelta(days=keep_days)).isoformat()
    seen = {repo: day for repo, day in seen.items() if day >= cutoff}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def collect(gh, cfg: Config, today: dt.date, errors: list[str]) -> list[dict]:
    """Merge trending and newly created repos into one candidate list."""
    by_name: dict[str, dict] = {}
    try:
        for c in gh.trending("daily"):
            by_name[c["repo"]] = {**c, "sources": ["今日熱門"]}
    except (OSError, ValueError, KeyError) as e:
        errors.append(f"熱門榜讀取失敗：{e}")
    try:
        for c in gh.new_repos(cfg.new_repo_days, 50, today):
            if c["repo"] in by_name:  # on both lists: API fields win, keep today's star gain
                by_name[c["repo"]] = {**by_name[c["repo"]], **c,
                                      "sources": ["今日熱門", f"{cfg.new_repo_days} 天內新建"]}
            else:
                by_name[c["repo"]] = {**c, "sources": [f"{cfg.new_repo_days} 天內新建"]}
    except (OSError, ValueError, KeyError) as e:
        errors.append(f"新項目搜尋失敗：{e}")
    return list(by_name.values())


def run(gh, llm, cfg: Config, today: dt.date | None = None) -> RunResult:
    """One radar run. `gh` reads GitHub; `llm` judges candidates, or None for keyword matching."""
    today = today or dt.date.today()
    errors: list[str] = []
    candidates = collect(gh, cfg, today, errors)
    n_candidates = len(candidates)

    seen = load_seen(cfg.state_file)
    recent = (today - dt.timedelta(days=cfg.dedupe_days)).isoformat()
    pool = [c for c in candidates
            if not blocked(c) and not c.get("archived") and seen.get(c["repo"], "") < recent]
    pool.sort(key=lambda c: momentum(c, today), reverse=True)
    shortlist = pool[: cfg.shortlist]

    use_llm = llm is not None
    for cand in shortlist:
        if "created" not in cand:  # trending-only entries lack metadata
            try:
                cand.update(gh.repo(cand["repo"]))
            except (OSError, ValueError, KeyError) as e:
                errors.append(f"{cand['repo']} 資料讀取失敗：{e}")
        cand["readme"] = gh.readme(cand["repo"])
        judgement = llm.judge(cand, cfg.interests) if use_llm else None
        if judgement is None:
            judgement = keyword_judge(cand, cfg.keywords)
            judgement["fallback"] = True
        cand.update(judgement)
        cand["momentum"] = round(momentum(cand, today), 1)
        cand["good"], cand["warn"] = health_notes(cand, today)

    ranked = sorted(shortlist, key=lambda c: (c["relevance"], math.log1p(c["momentum"])), reverse=True)
    picks = [c for c in ranked if c["relevance"] >= 2][: cfg.picks]
    others = [c for c in ranked if c not in picks]

    for c in picks:
        seen[c["repo"]] = today.isoformat()
    save_seen(cfg.state_file, seen, today)

    llm_name = llm.name if use_llm else "none（關鍵字比對）"
    if use_llm and any(c.get("fallback") for c in shortlist):
        errors.append("部分項目 LLM 回應無法解析，改用關鍵字比對")
    return RunResult(today, picks, others, n_candidates, llm_name, errors)
