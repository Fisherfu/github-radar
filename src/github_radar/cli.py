"""Command line.

  github-radar run [--mail]   write today's report (and email it)
  github-radar mail           email the latest report
  github-radar check          test GitHub, Ollama and mail settings
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import smtplib
import socket
import sys
import tomllib
from pathlib import Path

from . import agent, mailer, report
from .github import GitHub
from .llm import Ollama

SOURCE_CONFIG = Path(__file__).resolve().parents[2] / "config.toml"


def default_config() -> Path:
    """config.toml in the current folder, else the one in the source tree (editable install)."""
    here = Path.cwd() / "config.toml"
    return here if here.exists() else SOURCE_CONFIG


def load_config(path: Path) -> tuple[agent.Config, dict]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    r = data.get("radar", {})
    base = path.parent
    cfg = agent.Config(
        interests=r["interests"],
        keywords=r.get("keywords", []),
        new_repo_days=r.get("new_repo_days", 7),
        shortlist=r.get("shortlist", 12),
        picks=r.get("picks", 5),
        dedupe_days=r.get("dedupe_days", 7),
        report_dir=base / r.get("report_dir", "reports"),
        state_file=base / "state" / "seen.json",
    )
    return cfg, data.get("llm", {})


def make_llm(llm_cfg: dict, disabled: bool):
    if disabled or llm_cfg.get("backend", "ollama") == "none":
        return None, None
    llm = Ollama(llm_cfg.get("model", "qwen3:4b-instruct"), llm_cfg.get("url", "http://localhost:11434"),
                 llm_cfg.get("timeout", 180))
    if not llm.available():
        return None, f"連不到 Ollama 或沒有模型 {llm.model}，改用關鍵字比對"
    return llm, None


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="github-radar")
    ap.add_argument("command", choices=["run", "mail", "check"])
    ap.add_argument("--config", type=Path, default=None, help="default: ./config.toml")
    ap.add_argument("--no-llm", action="store_true", help="use keyword matching instead of the LLM")
    ap.add_argument("--mail", action="store_true", help="email the report after writing it")
    args = ap.parse_args(argv)
    args.config = args.config or default_config()

    cfg, llm_cfg = load_config(args.config)
    mailer.load_env_file(args.config.parent / ".env")

    if args.command == "mail":
        reports = sorted(cfg.report_dir.glob("GitHub日報_*.md"))
        if not reports:
            print("還沒有日報，先執行 github-radar run")
            return 1
        return send(reports[-1])

    llm, llm_note = make_llm(llm_cfg, args.no_llm)

    if args.command == "check":
        gh = GitHub()
        try:
            print(f"GitHub 熱門榜：{len(gh.trending())} 個項目")
        except (OSError, ValueError, KeyError) as e:
            print(f"GitHub 熱門榜：失敗（{e}）")
        print(f"LLM：{llm.name if llm else llm_note or '已關閉'}")
        print(f"日報資料夾：{cfg.report_dir}")
        missing = mailer.missing_settings()
        print("寄信設定：" + ("缺少 " + "、".join(missing) if missing else f"寄給 {os.environ['MAIL_TO']}"))
        return 0

    started = dt.datetime.now()
    result = agent.run(GitHub(), llm, cfg)
    if llm_note:
        result.errors.insert(0, llm_note)
    path = report.write(result, cfg)
    secs = (dt.datetime.now() - started).total_seconds()
    print(f"已寫好 {path}（入選 {len(result.picks)} 個，用時 {secs:.0f} 秒）")
    for e in result.errors:
        print(f"備註：{e}")
    return send(path) if args.mail else 0


def send(path: Path) -> int:
    try:
        to = mailer.send_report(path)
    except socket.gaierror as e:
        print(f"寄信失敗：找不到寄信伺服器，請檢查 SMTP_HOST 是否為 smtp.gmail.com（{e}）")
        return 1
    except smtplib.SMTPAuthenticationError as e:
        print(f"寄信失敗：帳號或密碼被拒，SMTP_PASS 要用 Gmail 應用程式密碼（{e}）")
        return 1
    except (OSError, RuntimeError, ValueError, smtplib.SMTPException) as e:
        print(f"寄信失敗：{e}")
        return 1
    print(f"已寄出 {path.name} 給 {to}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
