"""GitHub API client for public repo metadata, ZIP archive download, commits, issues, and PRs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings

_OWNER_REPO_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


def parse_github_url(url: str) -> Tuple[str, str]:
    parsed = urlparse(url.strip())
    if parsed.hostname not in {"github.com", "www.github.com"}:
        raise ValueError("Only github.com repository URLs are supported.")
    m = _OWNER_REPO_RE.match(parsed.path)
    if not m:
        raise ValueError("Expected URL format: https://github.com/<owner>/<repository>")
    owner, repo = m.group(1), m.group(2)
    return owner, repo


class GitHubClient:
    """Async GitHub REST client; works without a token for public repositories."""

    BASE_URL = "https://api.github.com"

    def __init__(self, token: Optional[str] = None, timeout: Optional[int] = None) -> None:
        settings = get_settings()
        self.token = (token if token is not None else settings.github_token).strip()
        self.timeout = timeout or settings.github_request_timeout

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "CodeTrace-Investigation-Assistant",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def get_repo_info(self, owner: str, repo: str) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            resp = await client.get(f"{self.BASE_URL}/repos/{owner}/{repo}", headers=self._headers())
            if resp.status_code == 404:
                raise ValueError(f"Repository '{owner}/{repo}' not found or is private.")
            if resp.status_code == 403 and "rate limit" in resp.text.lower():
                raise ValueError(
                    "GitHub API rate limit exceeded. Configure GITHUB_TOKEN in .env to increase limits."
                )
            resp.raise_for_status()
            return resp.json()

    async def download_zipball(
        self,
        owner: str,
        repo: str,
        ref: Optional[str],
        dest_zip: Path,
        max_bytes: int = 50 * 1024 * 1024,
    ) -> None:
        endpoint = f"{self.BASE_URL}/repos/{owner}/{repo}/zipball"
        if ref:
            endpoint = f"{endpoint}/{ref}"
        dest_zip.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=max(self.timeout, 60), follow_redirects=True) as client:
            async with client.stream("GET", endpoint, headers=self._headers()) as resp:
                if resp.status_code == 404:
                    raise ValueError(f"Could not download '{owner}/{repo}' (ref={ref or 'default'}).")
                if resp.status_code == 403 and "rate limit" in resp.text.lower():
                    raise ValueError("GitHub API rate limit exceeded while downloading archive.")
                resp.raise_for_status()
                written = 0
                with open(dest_zip, "wb") as f:
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        written += len(chunk)
                        if written > max_bytes:
                            raise ValueError(
                                f"Repository archive exceeds maximum upload limit ({max_bytes // (1024*1024)} MB)."
                            )
                        f.write(chunk)

    async def fetch_context(self, owner: str, repo: str, limit: int = 10) -> Dict[str, Any]:
        """Fetch recent commits, issues, and pull requests (best-effort, non-fatal)."""
        context: Dict[str, Any] = {
            "commits": [],
            "issues": [],
            "pull_requests": [],
            "token_used": bool(self.token),
        }
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            # Commits
            try:
                r = await client.get(
                    f"{self.BASE_URL}/repos/{owner}/{repo}/commits",
                    params={"per_page": limit},
                    headers=self._headers(),
                )
                if r.status_code == 200:
                    context["commits"] = [
                        {
                            "sha": c.get("sha", "")[:8],
                            "message": (c.get("commit", {}).get("message") or "").splitlines()[0][:200],
                            "author": c.get("commit", {}).get("author", {}).get("name", ""),
                            "date": c.get("commit", {}).get("author", {}).get("date", ""),
                            "url": c.get("html_url", ""),
                        }
                        for c in r.json()
                    ]
            except Exception:
                pass

            # Pull requests
            try:
                r = await client.get(
                    f"{self.BASE_URL}/repos/{owner}/{repo}/pulls",
                    params={"state": "all", "per_page": limit},
                    headers=self._headers(),
                )
                if r.status_code == 200:
                    context["pull_requests"] = [
                        {
                            "number": pr.get("number"),
                            "title": pr.get("title", "")[:200],
                            "state": pr.get("state", ""),
                            "user": (pr.get("user") or {}).get("login", ""),
                            "created_at": pr.get("created_at", ""),
                            "url": pr.get("html_url", ""),
                        }
                        for pr in r.json()
                    ]
            except Exception:
                pass

            # Issues (exclude PRs)
            try:
                r = await client.get(
                    f"{self.BASE_URL}/repos/{owner}/{repo}/issues",
                    params={"state": "all", "per_page": limit + 5},
                    headers=self._headers(),
                )
                if r.status_code == 200:
                    issues: List[Dict[str, Any]] = []
                    for item in r.json():
                        if "pull_request" in item:
                            continue
                        issues.append(
                            {
                                "number": item.get("number"),
                                "title": item.get("title", "")[:200],
                                "state": item.get("state", ""),
                                "labels": [lb.get("name", "") for lb in item.get("labels", [])[:5]],
                                "created_at": item.get("created_at", ""),
                                "url": item.get("html_url", ""),
                            }
                        )
                        if len(issues) >= limit:
                            break
                    context["issues"] = issues
            except Exception:
                pass

        return context
