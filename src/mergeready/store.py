"""Save GitHub data into MySQL. Every function is safe to call repeatedly with the same data."""

from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from mergeready.github_client import PullRequestInfo, RepoInfo
from mergeready.models import RUN_CANCELLED, RUN_QUEUED, PullRequest, Repo, Run


@dataclass
class PrUpsertResult:
    pr: PullRequest
    is_new: bool  # first time we have seen this PR
    sha_changed: bool  # existing PR whose head commit changed (i.e. someone pushed)


def upsert_repo(session: Session, info: RepoInfo) -> Repo:
    repo = session.scalar(select(Repo).where(Repo.github_id == info.github_id))
    if repo is None:
        repo = Repo(
            github_id=info.github_id,
            owner=info.owner,
            name=info.name,
            full_name=info.full_name,
        )
        session.add(repo)
    else:
        # owner/name can change if the repo is renamed or transferred
        repo.owner = info.owner
        repo.name = info.name
        repo.full_name = info.full_name
    session.flush()  # assigns repo.id without committing
    return repo


def upsert_pr(session: Session, repo_id: int, info: PullRequestInfo) -> PrUpsertResult:
    pr = session.scalar(
        select(PullRequest).where(
            PullRequest.repo_id == repo_id, PullRequest.number == info.number
        )
    )
    if pr is None:
        pr = PullRequest(
            repo_id=repo_id,
            number=info.number,
            title=info.title,
            author=info.author,
            base_ref=info.base_ref,
            head_ref=info.head_ref,
            head_sha=info.head_sha,
            state=info.state,
            draft=info.draft,
        )
        session.add(pr)
        session.flush()
        return PrUpsertResult(pr, is_new=True, sha_changed=False)

    sha_changed = pr.head_sha != info.head_sha
    # SQLAlchemy only sends an UPDATE (and bumps updated_at) if a value really changed.
    pr.title = info.title
    pr.author = info.author
    pr.base_ref = info.base_ref
    pr.head_ref = info.head_ref
    pr.head_sha = info.head_sha
    pr.state = info.state
    pr.draft = info.draft
    session.flush()
    return PrUpsertResult(pr, is_new=False, sha_changed=sha_changed)


def cancel_invalid_queued_runs(session: Session, repo_id: int, pr: PullRequest) -> int:
    """Cancel queued runs that no longer make sense. Returns how many were cancelled.

    A queued run is only valid if the PR is open, not a draft, and the run is for the
    PR's current head commit. So this handles closed PRs, superseded pushes (the newer
    commit makes the old queued run stale), and PRs turned back into drafts.
    Only 'queued' runs are touched; runs already in progress are left alone.
    """
    stmt = update(Run).where(
        Run.repo_id == repo_id, Run.pr_number == pr.number, Run.status == RUN_QUEUED
    )
    if pr.state == "open" and not pr.draft:
        stmt = stmt.where(Run.head_sha != pr.head_sha)  # keep the run for the current commit
    return session.execute(stmt.values(status=RUN_CANCELLED)).rowcount


def ensure_run(session: Session, repo_id: int, pr: PullRequest) -> bool:
    """Make sure an open, non-draft PR has a queued run for its current head commit.

    Returns True if a run was created (or a cancelled one requeued). Rule instead of
    "react to events": this also handles a draft being marked ready (no new SHA, but now
    reviewable), a closed PR being reopened, and polls we missed.
    UNIQUE(repo_id, pr_number, head_sha) is the safety net.
    """
    if pr.state != "open" or pr.draft:
        return False
    run = session.scalar(
        select(Run).where(
            Run.repo_id == repo_id,
            Run.pr_number == pr.number,
            Run.head_sha == pr.head_sha,
        )
    )
    if run is None:
        session.add(
            Run(repo_id=repo_id, pr_number=pr.number, head_sha=pr.head_sha, status=RUN_QUEUED)
        )
        session.flush()
        return True
    if run.status == RUN_CANCELLED:
        run.status = RUN_QUEUED  # PR became reviewable again at the same commit
        session.flush()
        return True
    return False  # queued, running, succeeded or failed: nothing to do


def close_missing_prs(
    session: Session, repo_id: int, open_numbers: set[int]
) -> list[PullRequest]:
    """Mark PRs we stored as open, but GitHub no longer lists as open, as closed.

    Only call this after successfully fetching the repo's COMPLETE open-PR list.
    Note: closed and merged PRs both end up as 'closed' here.
    """
    stored_open = session.scalars(
        select(PullRequest).where(PullRequest.repo_id == repo_id, PullRequest.state == "open")
    )
    closed = [pr for pr in stored_open if pr.number not in open_numbers]
    for pr in closed:
        pr.state = "closed"
    session.flush()
    return closed
