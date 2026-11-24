"""Rate-limit handling in GitHubClient and the poll loop, using a fake GitHub."""

import threading
import time
from types import SimpleNamespace

import httpx
import pytest

from mergeready.github_client import GitHubClient, RateLimited
from mergeready.poller import run_loop


class FakeAuth:
    def get_installation_token(self, installation_id: int):
        return SimpleNamespace(token="fake-token")


def make_client(handler) -> GitHubClient:
    http = httpx.Client(base_url="https://api.test", transport=httpx.MockTransport(handler))
    return GitHubClient(FakeAuth(), client=http, sleep=lambda s: None)  # type: ignore[arg-type]


def rl_headers(remaining: int, reset_in: float = 600, limit: int = 5000) -> dict[str, str]:
    return {
        "x-ratelimit-limit": str(limit),
        "x-ratelimit-remaining": str(remaining),
        "x-ratelimit-reset": str(int(time.time() + reset_in)),
    }


def test_remaining_budget_is_read_from_responses_including_304():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("if-none-match"):
            return httpx.Response(304, headers=rl_headers(4000))
        return httpx.Response(200, json=[], headers={**rl_headers(4001), "etag": '"v1"'})

    client = make_client(handler)
    client._get(1, "/x")
    assert client.lowest_remaining == 4001
    client._get(1, "/x")  # the 304
    assert client.lowest_remaining == 4000


def test_primary_limit_403_raises_with_wait_until_reset():
    client = make_client(lambda r: httpx.Response(403, headers=rl_headers(0, reset_in=120)))
    with pytest.raises(RateLimited) as exc:
        client._get(1, "/x")
    assert 115 < exc.value.retry_after < 125


def test_429_uses_retry_after_header():
    client = make_client(lambda r: httpx.Response(429, headers={"retry-after": "30"}))
    with pytest.raises(RateLimited) as exc:
        client._get(1, "/x")
    assert exc.value.retry_after == 30


def test_secondary_limit_without_headers_waits_at_least_a_minute():
    body = {"message": "You have exceeded a secondary rate limit. Please wait."}
    client = make_client(lambda r: httpx.Response(403, json=body))
    with pytest.raises(RateLimited) as exc:
        client._get(1, "/x")
    assert exc.value.retry_after >= 60


def test_ordinary_403_is_not_treated_as_rate_limit():
    body = {"message": "Resource not accessible by integration"}
    client = make_client(lambda r: httpx.Response(403, json=body, headers=rl_headers(4000)))
    with pytest.raises(httpx.HTTPStatusError):  # a real error, surfaced as such
        client._get(1, "/x")


def test_nearly_exhausted_budget_blocks_requests_without_calling_github():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json=[], headers=rl_headers(5))  # only 5 left

    client = make_client(handler)
    client._get(1, "/x")  # allowed: budget was unknown, now we learn it is low
    with pytest.raises(RateLimited):
        client._get(1, "/x")
    assert len(calls) == 1  # the second request was never sent


def test_requests_resume_after_reset_time_passes():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json=[], headers=rl_headers(0, reset_in=-5))  # reset in the past

    client = make_client(handler)
    client._get(1, "/x")
    client._get(1, "/x")  # budget "0" but the reset time has passed, so go ahead
    assert len(calls) == 2


def test_poll_loop_waits_as_long_as_github_asks_and_keeps_going():
    waits = []

    class RecordingEvent(threading.Event):
        def wait(self, timeout=None):  # don't really sleep; just record
            waits.append(timeout)
            return False

    calls = []

    def sync():
        calls.append(1)
        if len(calls) == 1:
            raise RateLimited(300, "test")

    run_loop(sync, interval_seconds=60, stop=RecordingEvent(), max_cycles=2)
    assert waits == [300]  # waited 300s (not the usual 60s) after the rate limit
    assert len(calls) == 2  # and the loop carried on


def test_poll_loop_caps_absurd_waits():
    waits = []

    class RecordingEvent(threading.Event):
        def wait(self, timeout=None):
            waits.append(timeout)
            return False

    def sync():
        raise RateLimited(10**6, "test")

    run_loop(sync, interval_seconds=60, stop=RecordingEvent(), max_cycles=2)
    assert waits == [3600]  # one wait, between the two cycles, capped at an hour
