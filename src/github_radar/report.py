"""Render a run as a Markdown daily report, plus a JSON record of the same run."""

from __future__ import annotations

import json
from pathlib import Path

from .agent import Config, RunResult


def _stars(c: dict) -> str:
    s = f"⭐ {c['stars']:,}" if c.get("stars") is not None else "⭐ ?"
    if c.get("stars_gained"):
        s += f"（今日 +{c['stars_gained']:,}）"
    return s


def render(result: RunResult, cfg: Config) -> str:
    lines = [
        f"# GitHub 每日雷達 · {result.date.isoformat()}",
        "",
        f"方向：{'、'.join(cfg.interests)}",
        (f"今天看了 {result.n_candidates} 個候選，細讀 {len(result.picks) + len(result.others)} 個，"
        f"入選 {len(result.picks)} 個。摘要模型：{result.llm_name}"),
        "",
    ]
    if not result.picks:
        lines += ["今天沒有符合你方向的好貨。", ""]
    for i, c in enumerate(result.picks, 1):
        check = "；".join(c["good"]) or "—"
        if c["warn"]:
            check += "。⚠ " + "；".join(c["warn"])
        lines += [
            f"## {i}. [{c['repo']}]({c['url']})",
            "",
            f"{_stars(c)} · {c.get('language') or '—'} · {c.get('category') or ''} · 來源：{'、'.join(c['sources'])}",
            "",
            f"- **它是什麼**：{c['what']}",
            f"- **對你有什麼用**：{c['why']}",
            f"- **體檢**：{check}",
            "",
        ]
    sections = [
        ("## 也值得一看（相關，但名額已滿）", [c for c in result.others if c["relevance"] >= 2]),
        ("## 熱門但不在你的方向", [c for c in result.others if c["relevance"] < 2]),
    ]
    for title, items in sections:
        if items:
            lines += [title, ""]
            lines += [f"- [{c['repo']}]({c['url']}) {_stars(c)}：{c['what']}" for c in items]
            lines.append("")
    if result.errors:
        lines += ["## 執行備註", ""] + [f"- {e}" for e in result.errors] + [""]
    lines += [
        "---",
        ("體檢一欄由 GitHub 公開資料計算，不是安全保證。陌生項目請先在獨立資料夾或虛擬環境裡試，"
        "不要把密碼或金鑰交給剛認識的項目，安裝包只從項目自己的 Releases 下載。"),
        "",
    ]
    return "\n".join(lines)


def write(result: RunResult, cfg: Config) -> Path:
    cfg.report_dir.mkdir(parents=True, exist_ok=True)
    day = result.date.isoformat()
    md_path = cfg.report_dir / f"GitHub日報_{day}.md"
    md_path.write_text(render(result, cfg), encoding="utf-8")
    record = {
        "date": day,
        "llm": result.llm_name,
        "n_candidates": result.n_candidates,
        "errors": result.errors,
        "picks": [_slim(c) for c in result.picks],
        "others": [_slim(c) for c in result.others],
    }
    (cfg.report_dir / f"{day}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1),
                                                encoding="utf-8")
    return md_path


def _slim(c: dict) -> dict:
    return {k: v for k, v in c.items() if k != "readme"}
