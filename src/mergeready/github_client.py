"""Thin client for the GitHub REST API, authenticated as an App installation."""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx

from mergeready.github_auth import GITHUB_API, GitHubAuth

log = logging.getLogger(__name__)


@dataclass
class RepoInfo:
    github_id: int
    owner: str
    name: str
    full_name: str


@dataclass
class PullRequestInfo:
    number: int
    title: str
    author: str
    base_ref: str  # branch being merged into
    head_ref: str  # branch with the changes
    head_sha: str  # latest commit on the head branch
    state: str  # "open" or "closed"
    draft: bool


def _parse_pr(raw: dict[str, Any]) -> PullRequestInfo:
    return PullRequestInfo(
        number=raw["number"],
        title=raw["title"],
        # user is null if the account was deleted; keep a placeholder instead of crashing
        author=(raw.get("user") or {}).get("login", "ghost"),
        base_ref=raw["base"]["ref"],
        head_ref=raw["head"]["ref"],
        head_sha=raw["head"]["sha"],
        state=raw["state"],
        draft=bool(raw.get("draft", False)),
    )


class GitHubClient:
    def __init__(
        self,
        auth: GitHubAuth,
        client: httpx.Client | None = None,
        base_url: str = GITHUB_API,
    ) -> None:
        self._auth = auth
        self._client = client or httpx.Client(base_url=base_url, timeout=15)

    def _headers(self, installation_id: int) -> dict[str, str]:
        token = self._auth.get_installation_token(installation_id).token
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _paginate(
        self, installation_id: int, path: str, params: dict[str, Any] | None = None
    ) -> Iterator[httpx.Response]:
        """Yield each page of a list endpoint, following the 'next' link GitHub provides."""
        params = {"per_page": 100, **(params or {})}
        url: str | None = path
        while url:
            resp = self._client.get(url, headers=self._headers(installation_id), params=params)
            resp.raise_for_status()
            yield resp
            # GitHub returns the full URL of the next page in the Link header.
            url = resp.links.get("next", {}).get("url")
            params = None  # the next URL already contains the query string

    def list_repos(self, installation_id: int) -> list[RepoInfo]:
        """Repos this installation can access (all, or the selected ones)."""
        repos: list[RepoInfo] = []
        for page in self._paginate(installation_id, "/installation/repositories"):
            for r in page.json()["repositories"]:
                repos.append(
                    RepoInfo(
                        github_id=r["id"],
                        owner=r["owner"]["login"],
                        name=r["name"],
                        full_name=r["full_name"],
                    )
                )
        return repos

    def list_open_prs(self, installation_id: int, full_name: str) -> list[PullRequestInfo]:
        """All open PRs of a repo ("owner/name"). The list endpoint already includes
        title, author, branches, head SHA and draft flag, so no per-PR call is needed."""
        prs: list[PullRequestInfo] = []
        for page in self._paginate(
            installation_id, f"/repos/{full_name}/pulls", {"state": "open"}
        ):
            prs.extend(_parse_pr(raw) for raw in page.json())
        return prs
