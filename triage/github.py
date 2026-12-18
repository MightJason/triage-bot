"""Minimal GitHub REST client (standard library only).

Reading public repositories works without a token (60 requests/hour).
Set GITHUB_TOKEN for higher limits, private repos, or --apply.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from collections import Counter

from .models import Issue, RepoContext

API = "https://api.github.com"


class GitHubError(Exception):
    pass


class GitHub:
    def __init__(self, token: str | None = None):
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN")

    def request(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(
            API + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "triage-bot",
                **({"Authorization": f"Bearer {self.token}"} if self.token else {}),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code == 403 and e.headers.get("X-RateLimit-Remaining") == "0":
                raise GitHubError("GitHub rate limit reached. Set GITHUB_TOKEN to raise it.") from e
            if e.code == 404:
                raise GitHubError(f"Not found: {path} (private repo? set GITHUB_TOKEN)") from e
            raise GitHubError(f"GitHub API error {e.code} on {path}") from e

    def get(self, path: str):
        return self.request("GET", path)

    # ------------------------------------------------------------------ reads
    def issues(self, repo: str, state: str = "open", limit: int = 20) -> list[Issue]:
        items = self.get(f"/repos/{repo}/issues?state={state}&per_page={min(limit * 2, 100)}&sort=created")
        issues = [
            Issue(
                number=i["number"], title=i["title"], body=(i.get("body") or "")[:4000],
                author=(i.get("user") or {}).get("login", ""), labels=[l["name"] for l in i.get("labels", [])],
                url=i["html_url"],
            )
            for i in items if "pull_request" not in i  # the issues endpoint also returns PRs
        ]
        return issues[:limit]

    def labels(self, repo: str) -> dict[str, str]:
        return {l["name"]: l.get("description") or "" for l in self.get(f"/repos/{repo}/labels?per_page=100")}

    def codeowners(self, repo: str) -> str | None:
        for path in (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"):
            try:
                data = self.get(f"/repos/{repo}/contents/{path}")
                return base64.b64decode(data["content"]).decode("utf-8", "replace")
            except GitHubError:
                continue
        return None

    def top_level_dirs(self, repo: str) -> list[str]:
        return [c["name"] for c in self.get(f"/repos/{repo}/contents/") if c["type"] == "dir" and not c["name"].startswith(".")]

    def frequent_committers(self, repo: str, path: str, n: int = 3) -> list[str]:
        commits = self.get(f"/repos/{repo}/commits?path={path}&per_page=50")
        logins = Counter(c["author"]["login"] for c in commits if c.get("author") and not c["author"]["login"].endswith("[bot]"))
        return [login for login, _ in logins.most_common(n)]

    # ------------------------------------------------------------------ writes (used only with --apply)
    def add_labels(self, repo: str, number: int, labels: list[str]) -> None:
        self.request("POST", f"/repos/{repo}/issues/{number}/labels", {"labels": labels})


def parse_codeowners(text: str) -> dict[str, list[str]]:
    """'/src/api/ @alice @org/team' -> {'src/api': ['alice', 'org/team']}. Later lines win, like GitHub."""
    owners: dict[str, list[str]] = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        pattern, *people = line.split()
        people = [p.lstrip("@") for p in people if p.startswith("@")]
        if people:
            owners[pattern.strip("/") or "*"] = people
    return owners


def build_context(gh: GitHub, repo: str, max_dirs: int = 8) -> RepoContext:
    """Gather labels, ownership and recent issues for one repository."""
    codeowners = gh.codeowners(repo)
    if codeowners:
        owners = parse_codeowners(codeowners)
    else:
        # No CODEOWNERS file: infer ownership from who commits to each top-level directory.
        owners = {d: gh.frequent_committers(repo, d) for d in gh.top_level_dirs(repo)[:max_dirs]}
        owners = {d: people for d, people in owners.items() if people}
    recent = gh.issues(repo, state="all", limit=50)
    return RepoContext(name=repo, labels=gh.labels(repo), owners=owners, recent_issues=recent)
