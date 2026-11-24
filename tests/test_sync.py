"""Sync behaviour end to end: fake GitHub -> real client -> sync_once -> real MySQL."""

import httpx
import pytest
from sqlalchemy import select

from fake_github import sha
from mergeready.github_client import PullRequestInfo, _parse_pr
from mergeready.models import RUN_RUNNING, PullRequest, Repo, Run
from mergeready.sync import SyncSummary, sync_once

REPO = "me/app"


@pytest.fixture
def world(github, auth, session_factory):
    """One repo, a client wired to the fake GitHub, and helpers to poll and inspect."""
    github.add_repo(REPO)
    client = github.client()

    class World:
        gh = github
        factory = session_factory

        def poll(self) -> SyncSummary:
            return sync_once(auth, client, session_factory)

        def runs(self) -> list[tuple[int, str, str]]:
            with session_factory() as s:
                rows = s.scalars(select(Run).order_by(Run.id))
                return [(r.pr_number, r.head_sha[0], r.status) for r in rows]

        def prs(self) -> list[tuple[int, str, bool, str]]:
            with session_factory() as s:
                rows = s.scalars(select(PullRequest).order_by(PullRequest.number))
                return [(p.number, p.state, p.draft, p.head_sha[0]) for p in rows]

        def set_running(self, pr_number: int, head: str) -> None:
            with session_factory.begin() as s:
                run = s.scalars(
                    select(Run).where(Run.pr_number == pr_number, Run.head_sha == sha(head))
                ).one()
                run.status = RUN_RUNNING

    return World()


# ---- the five scenarios from the roadmap ------------------------------------------------

def test_new_pr_is_stored_and_gets_one_queued_run(world):
    world.gh.open_pr(REPO, 1, sha("a"), title="Add feature")
    summary = world.poll()

    assert world.prs() == [(1, "open", False, "a")]
    assert world.runs() == [(1, "a", "queued")]
    assert (summary.prs_new, summary.runs_created) == (1, 1)
    with world.factory() as s:
        repo = s.scalars(select(Repo)).one()
        assert repo.full_name == REPO
        pr = s.scalars(select(PullRequest)).one()
        assert (pr.title, pr.author, pr.base_ref, pr.head_ref) == (
            "Add feature", "alice", "main", "feature-1")


def test_duplicate_poll_creates_nothing_and_is_all_304(world):
    world.gh.open_pr(REPO, 1, sha("a"))
    world.poll()
    second = world.poll()

    assert world.runs() == [(1, "a", "queued")]
    assert (second.prs_new, second.runs_created, second.runs_cancelled) == (0, 0, 0)
    assert second.not_modified == second.api_requests > 0  # nothing changed: all free 304s


def test_new_push_queues_new_run_and_cancels_the_stale_one(world):
    world.gh.open_pr(REPO, 1, sha("a"))
    world.poll()
    world.gh.push(REPO, 1, sha("b"))
    summary = world.poll()

    assert world.prs() == [(1, "open", False, "b")]
    assert world.runs() == [(1, "a", "cancelled"), (1, "b", "queued")]
    assert (summary.prs_sha_changed, summary.runs_created, summary.runs_cancelled) == (1, 1, 1)


def test_push_does_not_cancel_a_run_already_in_progress(world):
    world.gh.open_pr(REPO, 1, sha("a"))
    world.poll()
    world.set_running(1, "a")
    world.gh.push(REPO, 1, sha("b"))
    world.poll()

    assert world.runs() == [(1, "a", "running"), (1, "b", "queued")]


def test_draft_pr_is_stored_but_gets_no_run_until_ready(world):
    world.gh.open_pr(REPO, 1, sha("a"), draft=True)
    world.poll()
    assert world.prs() == [(1, "open", True, "a")]
    assert world.runs() == []

    world.gh.set_draft(REPO, 1, False)  # marked "ready for review": same commit, no push
    world.poll()
    assert world.runs() == [(1, "a", "queued")]


def test_closed_pr_is_marked_closed_and_its_queued_run_cancelled(world):
    world.gh.open_pr(REPO, 1, sha("a"))
    world.gh.open_pr(REPO, 2, sha("c"))
    world.poll()
    world.gh.close_pr(REPO, 1)
    summary = world.poll()

    assert world.prs() == [(1, "closed", False, "a"), (2, "open", False, "c")]
    assert world.runs() == [(1, "a", "cancelled"), (2, "c", "queued")]
    assert summary.prs_closed == 1


def test_reopened_pr_at_same_commit_is_requeued(world):
    world.gh.open_pr(REPO, 1, sha("a"))
    world.poll()
    world.gh.close_pr(REPO, 1)
    world.poll()
    world.gh.open_pr(REPO, 1, sha("a"))  # reopened, same commit
    world.poll()

    assert world.prs() == [(1, "open", False, "a")]
    assert world.runs() == [(1, "a", "queued")]  # still ONE run row, requeued


def test_pr_turned_back_into_draft_cancels_its_queued_run(world):
    world.gh.open_pr(REPO, 1, sha("a"))
    world.poll()
    world.gh.set_draft(REPO, 1, True)
    world.poll()
    assert world.runs() == [(1, "a", "cancelled")]


# ---- robustness ---------------------------------------------------------------------

def test_failed_fetch_does_not_wrongly_close_prs(world):
    world.gh.open_pr(REPO, 1, sha("a"))
    world.poll()
    world.gh.fail_repos[REPO] = 500  # GitHub is broken for this repo
    with pytest.raises(httpx.HTTPStatusError):
        world.poll()

    # The PR list could not be fetched, so we know nothing: it must NOT be marked closed.
    assert world.prs() == [(1, "open", False, "a")]
    assert world.runs() == [(1, "a", "queued")]

    del world.gh.fail_repos[REPO]  # GitHub recovers
    world.poll()
    assert world.prs() == [(1, "open", False, "a")]


def test_error_on_one_repo_keeps_work_already_saved_for_other_repos(world):
    world.gh.add_repo("me/second")
    world.gh.open_pr(REPO, 1, sha("a"))
    world.gh.open_pr("me/second", 5, sha("e"))
    world.gh.fail_repos["me/second"] = 500  # repos are processed in order: REPO, then second

    with pytest.raises(httpx.HTTPStatusError):
        world.poll()
    assert world.prs() == [(1, "open", False, "a")]  # first repo was saved
    assert world.runs() == [(1, "a", "queued")]

    del world.gh.fail_repos["me/second"]
    world.poll()
    assert sorted(p[0] for p in world.prs()) == [1, 5]  # next poll completes the job


def test_more_than_one_page_of_prs_is_all_stored(world):
    for n in range(1, 121):  # 120 PRs > 100 per page: needs following the Link header
        world.gh.open_pr(REPO, n, sha("a"))
    summary = world.poll()

    assert len(world.prs()) == 120
    assert summary.runs_created == 120
    pages = [u for u in world.gh.requests if "/pulls" in u]
    assert len(pages) == 2


def test_repo_without_prs_is_stored(world):
    summary = world.poll()
    assert summary.repos == 1 and summary.prs_seen == 0
    with world.factory() as s:
        assert [r.full_name for r in s.scalars(select(Repo))] == [REPO]


def test_renamed_repo_updates_the_same_row(world):
    world.gh.open_pr(REPO, 1, sha("a"))
    world.poll()
    world.gh.rename_repo(REPO, "me/renamed")
    world.poll()

    with world.factory() as s:
        repos = list(s.scalars(select(Repo)))
        assert [r.full_name for r in repos] == ["me/renamed"]  # same github_id: one row
        assert repos[0].name == "renamed"
    assert world.runs() == [(1, "a", "queued")]


def test_pr_with_deleted_author_account_is_stored_as_ghost(world):
    world.gh.open_pr(REPO, 1, sha("a"), user=None)  # GitHub returns "user": null
    world.poll()
    with world.factory() as s:
        assert s.scalars(select(PullRequest)).one().author == "ghost"


def test_parse_pr_maps_fields():
    info = _parse_pr({
        "number": 3, "title": "t", "user": {"login": "bob"}, "base": {"ref": "main"},
        "head": {"ref": "feat", "sha": sha("f")}, "state": "open", "draft": True,
    })
    assert info == PullRequestInfo(3, "t", "bob", "main", "feat", sha("f"), "open", True)
