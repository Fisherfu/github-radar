"""Read-only access to GitHub: the trending page and the public REST API.

No login is needed. Without a token the REST API allows 60 requests an hour
(10 for search), which covers one daily run. Set GITHUB_TOKEN to raise the limit.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import urllib.parse
import urllib.request

API = "https://api.github.com"
USER_AGENT = "github-radar/0.1"


class GitHub:
    def __init__(self, token: str | None = None, timeout: int = 30):
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN")
        self.timeout = timeout

    def _get(self, url: str, accept: str = "application/vnd.github+json") -> bytes:
        headers = {"User-Agent": USER_AGENT, "Accept": accept}
        if self.token and url.startswith(API):
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read()

    def trending(self, since: str = "daily") -> list[dict]:
        page = self._get(f"https://github.com/trending?since={since}", accept="text/html")
        return parse_trending(page.decode("utf-8", "replace"))

    def new_repos(self, days: int, limit: int, today: dt.date) -> list[dict]:
        """Repos created in the last `days` days, most starred first."""
        since = (today - dt.timedelta(days=days)).isoformat()
        query = urllib.parse.urlencode(
            {"q": f"created:>{since}", "sort": "stars", "order": "desc", "per_page": min(limit, 100)}
        )
        data = json.loads(self._get(f"{API}/search/repositories?{query}"))
        return [repo_fields(item) for item in data.get("items", [])]

    def repo(self, full_name: str) -> dict:
        return repo_fields(json.loads(self._get(f"{API}/repos/{full_name}")))

    def readme(self, full_name: str, max_chars: int = 3000) -> str:
        try:
            raw = self._get(f"{API}/repos/{full_name}/readme", accept="application/vnd.github.raw")
        except (OSError, ValueError, KeyError):
            return ""
        return raw.decode("utf-8", "replace")[:max_chars]


def repo_fields(item: dict) -> dict:
    """Keep the API fields the agent uses, under stable names."""
    return {
        "repo": item["full_name"],
        "url": item.get("html_url") or f"https://github.com/{item['full_name']}",
        "description": item.get("description") or "",
        "language": item.get("language"),
        "stars": item.get("stargazers_count", 0),
        "forks": item.get("forks_count", 0),
        "open_issues": item.get("open_issues_count", 0),
        "license": (item.get("license") or {}).get("spdx_id"),
        "created": (item.get("created_at") or "")[:10] or None,
        "pushed": (item.get("pushed_at") or "")[:10] or None,
        "archived": bool(item.get("archived")),
        "topics": item.get("topics") or [],
    }


_ARTICLE = re.compile(r'<article class="Box-row">(.*?)</article>', re.DOTALL)
_NAME = re.compile(r'<h2[^>]*>\s*<a[^>]*href="/([^"/]+/[^"/]+)"', re.DOTALL)
_DESC = re.compile(r'<p class="[^"]*col-9[^"]*">(.*?)</p>', re.DOTALL)
_LANG = re.compile(r'itemprop="programmingLanguage">([^<]+)<')
_STARS = re.compile(r'href="/[^"]+/stargazers"[^>]*>.*?</svg>\s*([\d,]+)\s*</a>', re.DOTALL)
_GAINED = re.compile(r"([\d,]+)\s+stars\s+(?:today|this week|this month)")


def _int(text: str) -> int:
    return int(text.replace(",", ""))


def parse_trending(page: str) -> list[dict]:
    """Parse github.com/trending. Returns [] if the page layout changed."""
    out = []
    for block in _ARTICLE.findall(page):
        name = _NAME.search(block)
        if not name:
            continue
        desc = _DESC.search(block)
        lang = _LANG.search(block)
        stars = _STARS.search(block)
        gained = _GAINED.search(block)
        full_name = name.group(1).strip()
        out.append({
            "repo": full_name,
            "url": f"https://github.com/{full_name}",
            "description": html.unescape(re.sub(r"<[^>]+>", "", desc.group(1))).strip() if desc else "",
            "language": lang.group(1).strip() if lang else None,
            "stars": _int(stars.group(1)) if stars else None,
            "stars_gained": _int(gained.group(1)) if gained else None,
        })
    return out
