"""Save GitHub data into MySQL. Every function is safe to call repeatedly with the same data."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from mergeready.github_client import PullRequestInfo, RepoInfo
from mergeready.models import PullRequest, Repo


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
