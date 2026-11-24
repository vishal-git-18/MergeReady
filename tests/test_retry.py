"""Retry with backoff, using a fake GitHub (httpx.MockTransport). Nothing really sleeps."""

from types import SimpleNamespace

import httpx
import pytest

from mergeready.github_client import GitHubClient
from mergeready.http_retry import send_with_retry


class FakeAuth:
    def get_installation_token(self, installation_id: int):
        return SimpleNamespace(token="fake-token")


def make_client(handler, sleeps: list[float]) -> GitHubClient:
    http = httpx.Client(base_url="https://api.test", transport=httpx.MockTransport(handler))
    return GitHubClient(FakeAuth(), client=http, sleep=sleeps.append)  # type: ignore[arg-type]


def test_502_then_success_returns_the_success():
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        return httpx.Response(502) if len(calls) == 1 else httpx.Response(200, json=["ok"])

    resp = make_client(handler, sleeps)._get(1, "/x")
    assert resp.json() == ["ok"]
    assert len(calls) == 2 and len(sleeps) == 1


def test_network_error_then_success():
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, json=["ok"])

    assert make_client(handler, sleeps)._get(1, "/x").json() == ["ok"]
    assert len(calls) == 3 and len(sleeps) == 2


def test_gives_up_after_max_retries_on_5xx():
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        return httpx.Response(503)

    with pytest.raises(httpx.HTTPStatusError):
        make_client(handler, sleeps)._get(1, "/x")
    assert len(calls) == 4  # 1 try + 3 retries
    assert len(sleeps) == 3


def test_gives_up_after_max_retries_on_network_error():
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("timed out")

    with pytest.raises(httpx.ReadTimeout):
        make_client(handler, sleeps)._get(1, "/x")
    assert len(calls) == 4 and len(sleeps) == 3


@pytest.mark.parametrize("status", [401, 404, 422])
def test_permanent_errors_are_not_retried(status):
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        return httpx.Response(status)

    with pytest.raises(httpx.HTTPStatusError):
        make_client(handler, sleeps)._get(1, "/x")
    assert len(calls) == 1 and sleeps == []


def test_backoff_grows_and_is_jittered():
    sleeps: list[float] = []
    send_with_retry(
        lambda: httpx.Response(500), retries=3, base_delay=1.0, sleep=sleeps.append
    )
    # nominal waits are 1s, 2s, 4s; jitter varies each by +-50%
    for actual, nominal in zip(sleeps, (1, 2, 4)):
        assert nominal * 0.5 <= actual <= nominal * 1.5
    assert len(sleeps) == 3


def test_retry_also_protects_the_auth_calls():
    from mergeready.github_auth import GitHubAuth

    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(502)
        return httpx.Response(200, json=[{"id": 5, "account": {"login": "me"}}])

    http = httpx.Client(base_url="https://api.test", transport=httpx.MockTransport(handler))
    auth = GitHubAuth(1, "unused", client=http, sleep=sleeps.append)
    auth._app_headers = lambda: {}  # skip real JWT signing; not what is under test
    assert auth.list_installations()[0].id == 5
    assert len(calls) == 2 and len(sleeps) == 1
