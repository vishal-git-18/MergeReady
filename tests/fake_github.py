"""A scriptable fake GitHub for tests.

Serves the endpoints MergeReady polls, with realistic behaviour: ETag + 304,
per_page/page pagination with a Link header, and injectable server errors.
Plug it into the real GitHubClient through httpx.MockTransport.
"""

import hashlib
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx

from mergeready.github_auth import Installation
from mergeready.github_client import GitHubClient

BASE = "https://api.test"


def sha(char: str) -> str:
    """A readable fake commit SHA: sha('a') -> 'aaaa...' (40 chars)."""
    return char * 40


class FakeAuth:
    """Stands in for GitHubAuth: one installation, no real tokens."""

    def list_installations(self):
        return [Installation(id=1, account="me")]

    def get_installation_token(self, installation_id: int):
        return SimpleNamespace(token="fake-token")


class FakeGitHub:
    def __init__(self) -> None:
        self._repos: dict[str, dict] = {}  # full_name -> {"id": int, "prs": {number: raw}}
        self.fail_repos: dict[str, int] = {}  # full_name -> HTTP status to return
        self.requests: list[str] = []  # every URL requested, for assertions

    # ---- scripting the world -------------------------------------------------
    def add_repo(self, full_name: str, github_id: int | None = None) -> None:
        self._repos[full_name] = {"id": github_id or 1000 + len(self._repos), "prs": {}}

    def rename_repo(self, old: str, new: str) -> None:
        self._repos[new] = self._repos.pop(old)

    def open_pr(self, full_name: str, number: int, head_sha: str, *, draft: bool = False,
                title: str = "A PR", user: str | None = "alice") -> None:
        self._repos[full_name]["prs"][number] = {
            "number": number,
            "title": title,
            "user": {"login": user} if user else None,
            "base": {"ref": "main"},
            "head": {"ref": f"feature-{number}", "sha": head_sha},
            "state": "open",
            "draft": draft,
        }

    def push(self, full_name: str, number: int, new_sha: str) -> None:
        self._repos[full_name]["prs"][number]["head"]["sha"] = new_sha

    def set_draft(self, full_name: str, number: int, draft: bool) -> None:
        self._repos[full_name]["prs"][number]["draft"] = draft

    def close_pr(self, full_name: str, number: int) -> None:
        """Closed/merged PRs simply stop appearing in the open list."""
        self._repos[full_name]["prs"].pop(number, None)

    # ---- the HTTP side -------------------------------------------------------
    def client(self) -> GitHubClient:
        http = httpx.Client(base_url=BASE, transport=httpx.MockTransport(self._handle))
        # sleep is a no-op so retry backoff does not slow tests down
        return GitHubClient(FakeAuth(), client=http, sleep=lambda s: None)  # type: ignore[arg-type]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        path = request.url.path

        if path == "/installation/repositories":
            body = {
                "total_count": len(self._repos),
                "repositories": [
                    {"id": r["id"], "name": name.split("/")[1], "full_name": name,
                     "owner": {"login": name.split("/")[0]}}
                    for name, r in self._repos.items()
                ],
            }
            return self._respond(request, body)

        if path.startswith("/repos/") and path.endswith("/pulls"):
            full_name = path.removeprefix("/repos/").removesuffix("/pulls")
            if full_name in self.fail_repos:
                return httpx.Response(self.fail_repos[full_name])
            return self._paged_prs(request, self._repos[full_name]["prs"])

        return httpx.Response(404)

    def _paged_prs(self, request: httpx.Request, prs: dict) -> httpx.Response:
        q = parse_qs(request.url.query.decode())
        per_page = int(q.get("per_page", ["30"])[0])
        page = int(q.get("page", ["1"])[0])
        items = list(prs.values())
        chunk = items[(page - 1) * per_page : page * per_page]
        headers = {}
        if page * per_page < len(items):
            nxt = urlparse(str(request.url))._replace(
                query=f"state=open&per_page={per_page}&page={page + 1}"
            ).geturl()
            headers["link"] = f'<{nxt}>; rel="next"'
        return self._respond(request, chunk, extra_headers=headers)

    @staticmethod
    def _respond(request: httpx.Request, body, extra_headers=None) -> httpx.Response:
        payload = json.dumps(body, sort_keys=True)
        etag = '"' + hashlib.sha1(payload.encode()).hexdigest()[:16] + '"'
        if request.headers.get("if-none-match") == etag:
            return httpx.Response(304, headers={"etag": etag})
        return httpx.Response(
            200, content=payload, headers={"etag": etag, "content-type": "application/json",
                                           **(extra_headers or {})}
        )
