"""One pass of: fetch repos and open PRs from GitHub, store them in MySQL."""

import logging
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from mergeready.github_auth import GitHubAuth
from mergeready.github_client import GitHubClient
from mergeready.store import ensure_run, upsert_pr, upsert_repo

log = logging.getLogger(__name__)


@dataclass
class SyncSummary:
    repos: int = 0
    prs_seen: int = 0
    prs_new: int = 0
    prs_sha_changed: int = 0
    prs_draft: int = 0
    runs_created: int = 0


def sync_once(
    auth: GitHubAuth, client: GitHubClient, session_factory: sessionmaker[Session]
) -> SyncSummary:
    summary = SyncSummary()
    for inst in auth.list_installations():
        for repo_info in client.list_repos(inst.id):
            prs = client.list_open_prs(inst.id, repo_info.full_name)
            # One transaction per repo: either all of its PRs are saved, or none.
            with session_factory.begin() as session:
                repo = upsert_repo(session, repo_info)
                summary.repos += 1
                for pr_info in prs:
                    result = upsert_pr(session, repo.id, pr_info)
                    summary.prs_seen += 1
                    summary.prs_new += result.is_new
                    summary.prs_sha_changed += result.sha_changed
                    summary.prs_draft += result.pr.draft
                    summary.runs_created += ensure_run(session, repo.id, result.pr)
    log.info("Sync done: %s", summary)
    return summary
