"""ETag caching in GitHubClient, using a fake GitHub (httpx.MockTransport)."""

from types import SimpleNamespace

import httpx
import pytest

from mergeready.github_client import GitHubClient


class FakeAuth:
    def get_installation_token(self, installation_id: int):
        return SimpleNamespace(token="fake-token")


def make_client(handler) -> GitHubClient:
    http = httpx.Client(base_url="https://api.test", transport=httpx.MockTransport(handler))
    return GitHubClient(FakeAuth(), client=http, sleep=lambda s: None)  # type: ignore[arg-type]


def test_second_request_is_conditional_and_304_returns_cached_data():
    seen_if_none_match = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_if_none_match.append(request.headers.get("if-none-match"))
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, json=[{"n": 1}], headers={"etag": '"v1"'})

    client = make_client(handler)
    first = client._get(1, "/things")
    second = client._get(1, "/things")

    assert seen_if_none_match == [None, '"v1"']  # 2nd request sent the saved ETag
    assert second.json() == first.json() == [{"n": 1}]  # 304 -> data from the cache
    assert (client.requests_made, client.not_modified) == (2, 1)


def test_changed_data_replaces_cache():
    version = {"etag": '"v1"', "body": [1]}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("if-none-match") == version["etag"]:
            return httpx.Response(304)
        return httpx.Response(200, json=version["body"], headers={"etag": version["etag"]})

    client = make_client(handler)
    assert client._get(1, "/things").json() == [1]
    version.update(etag='"v2"', body=[1, 2])  # something changed on GitHub
    assert client._get(1, "/things").json() == [1, 2]  # fresh 200, not the stale cache
    assert client._get(1, "/things").json() == [1, 2]  # and now v2 is what gets a 304
    assert client.not_modified == 1


def test_cache_is_per_url_params_and_installation():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=str(request.url), headers={"etag": '"same"'})

    client = make_client(handler)
    client._get(1, "/things", {"page": 1})
    client._get(1, "/things", {"page": 2})  # different params: must not get a 304 for page 1
    client._get(2, "/things", {"page": 1})  # different installation: separate cache
    assert client.not_modified == 0


def test_errors_raise_and_are_not_cached():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, headers={"etag": '"x"'})

    client = make_client(handler)
    with pytest.raises(httpx.HTTPStatusError):
        client._get(1, "/things")
    assert client._etag_cache == {}
