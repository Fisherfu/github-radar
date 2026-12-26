"""Email a report through SMTP (Gmail by default).

Settings come from environment variables, or from a local `.env` file next to
config.toml (never committed):
  SMTP_USER      sender address, e.g. you@gmail.com
  SMTP_PASSWORD  a Gmail app password (not the account password)
  MAIL_TO        recipient(s), comma separated
  SMTP_HOST      default smtp.gmail.com
  SMTP_PORT      default 465 (SSL)
"""

from __future__ import annotations

import html
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

REQUIRED = ("SMTP_USER", "SMTP_PASSWORD", "MAIL_TO")


def load_env_file(path: Path) -> None:
    """Read KEY=VALUE lines into os.environ without overriding variables already set."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def missing_settings() -> list[str]:
    return [k for k in REQUIRED if not os.environ.get(k)]


def _inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', text)


def markdown_to_html(md: str) -> str:
    """Convert the report's small Markdown subset: headings, bullets, links, bold, rules."""
    out, in_list = [], False
    for line in md.splitlines():
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("## "):
            out.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.strip() == "---":
            out.append("<hr>")
        elif line.strip():
            out.append(f"<p>{_inline(line)}</p>")
    if in_list:
        out.append("</ul>")
    body = "\n".join(out)
    return ('<html><body style="font-family:sans-serif;max-width:720px;line-height:1.6">'
            f"{body}</body></html>")


def build_message(report_md: str, subject: str, sender: str, to: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to
    msg.set_content(report_md)
    msg.add_alternative(markdown_to_html(report_md), subtype="html")
    return msg


def send_report(report_path: Path) -> str:
    """Send the report. Returns the recipient list. Raises on missing settings or SMTP errors."""
    missing = missing_settings()
    if missing:
        raise RuntimeError("缺少寄信設定：" + "、".join(missing))
    md = report_path.read_text(encoding="utf-8")
    first = md.splitlines()[0].lstrip("# ").strip() if md else report_path.stem
    to = os.environ["MAIL_TO"]
    msg = build_message(md, first, os.environ["SMTP_USER"], to)
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as smtp:
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)
    return to
