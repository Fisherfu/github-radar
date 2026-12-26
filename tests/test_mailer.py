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
        assert "SMTP_PASS" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_send_report_uses_ssl_on_465(tmp_path, monkeypatch):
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

        def send_message(self, msg, from_addr=None, to_addrs=None):
            sent["subject"] = msg["Subject"]
            sent["to"] = msg["To"]

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setenv("SMTP_USER", "s@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "pw")  # old name still accepted
    monkeypatch.delenv("SMTP_PASS", raising=False)
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setenv("MAIL_TO", "t@example.com")
    path = tmp_path / "r.md"
    path.write_text("# GitHub 每日雷達 · 2026-12-26\n- x", encoding="utf-8")
    assert mailer.send_report(path) == "t@example.com"
    assert sent == {"host": ("smtp.gmail.com", 465), "login": "s@example.com",
                    "subject": "GitHub 每日雷達 · 2026-12-26", "to": "t@example.com"}


def test_send_report_uses_starttls_like_stockalert(tmp_path, monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            calls.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            calls.append(("starttls",))

        def login(self, user, password):
            calls.append(("login", user, password))

        def send_message(self, msg, from_addr=None, to_addrs=None):
            calls.append(("send", from_addr, tuple(to_addrs)))

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    # values pasted into secrets often carry stray spaces or a trailing newline
    for k, v in {"SMTP_HOST": " smtp.gmail.com\n", "SMTP_PORT": "587 ", "SMTP_USER": "s@example.com\n",
                 "SMTP_PASS": " app ", "MAIL_TO": "a@example.com, b@example.com\n"}.items():
        monkeypatch.setenv(k, v)
    path = tmp_path / "r.md"
    path.write_text("# t", encoding="utf-8")
    assert mailer.send_report(path) == "a@example.com, b@example.com"
    assert calls == [("connect", "smtp.gmail.com", 587), ("starttls",), ("login", "s@example.com", "app"),
                     ("send", "s@example.com", ("a@example.com", "b@example.com"))]


def test_default_config_prefers_current_folder(tmp_path, monkeypatch):
    from github_radar import cli

    monkeypatch.chdir(tmp_path)
    assert cli.default_config() == cli.SOURCE_CONFIG  # nothing here: fall back to the source tree
    (tmp_path / "config.toml").write_text("", encoding="utf-8")
    assert cli.default_config() == tmp_path / "config.toml"
