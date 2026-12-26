import os

from github_radar import mailer


def test_markdown_to_html_handles_report_subset():
    md = "# 標題\n\n## 1. [a/b](https://github.com/a/b)\n\n- **它是什麼**：<x> & y\n\n---\n結尾"
    out = mailer.markdown_to_html(md)
    assert "<h1>標題</h1>" in out
    assert '<h2>1. <a href="https://github.com/a/b">a/b</a></h2>' in out
    assert "<li><b>它是什麼</b>：&lt;x&gt; &amp; y</li>" in out
    assert "<hr>" in out and "<p>結尾</p>" in out


def test_env_file_does_not_override(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# c\nMAIL_TO=a@example.com\nSMTP_USER='s@example.com'\n", encoding="utf-8")
    monkeypatch.setenv("MAIL_TO", "keep@example.com")
    monkeypatch.delenv("SMTP_USER", raising=False)
    mailer.load_env_file(env)
    assert os.environ["MAIL_TO"] == "keep@example.com"
    assert os.environ["SMTP_USER"] == "s@example.com"


def test_send_report_refuses_without_settings(tmp_path, monkeypatch):
    for k in mailer.REQUIRED:
        monkeypatch.delenv(k, raising=False)
    path = tmp_path / "r.md"
    path.write_text("# x", encoding="utf-8")
    try:
        mailer.send_report(path)
    except RuntimeError as e:
        assert "SMTP_PASSWORD" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_send_report_uses_smtp(tmp_path, monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, context=None, timeout=None):
            sent["host"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, password):
            sent["login"] = user

        def send_message(self, msg):
            sent["subject"] = msg["Subject"]
            sent["to"] = msg["To"]

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setenv("SMTP_USER", "s@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "pw")
    monkeypatch.setenv("MAIL_TO", "t@example.com")
    path = tmp_path / "r.md"
    path.write_text("# GitHub 每日雷達 · 2026-12-26\n- x", encoding="utf-8")
    assert mailer.send_report(path) == "t@example.com"
    assert sent == {"host": ("smtp.gmail.com", 465), "login": "s@example.com",
                    "subject": "GitHub 每日雷達 · 2026-12-26", "to": "t@example.com"}
