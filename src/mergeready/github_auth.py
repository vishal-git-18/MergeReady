"""GitHub App authentication.

Two steps:
1. Sign a short-lived JWT with the App's private key (.pem). This proves we are the App.
2. Exchange that JWT for an installation access token (valid ~1 hour). This token is
   what we use for repo and PR API calls on a specific installation.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
import jwt

from mergeready.http_retry import send_with_retry

log = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
# Refresh a cached token when it has less than this many seconds left.
REFRESH_MARGIN_SECONDS = 300


@dataclass
class Installation:
    id: int
    account: str  # login of the user/org the App is installed on


@dataclass
class InstallationToken:
    token: str
    expires_at: datetime


def create_app_jwt(app_id: int, private_key: str, now: float | None = None) -> str:
    now = int(now if now is not None else time.time())
    payload = {
        "iat": now - 60,  # backdated 60s to allow for clock drift
        "exp": now + 9 * 60,  # GitHub allows at most 10 minutes
        "iss": str(app_id),
    }
    return jwt.encode(payload, private_key, algorithm="RS256")


class GitHubAuth:
    def __init__(
        self,
        app_id: int,
        private_key: str,
        client: httpx.Client | None = None,
        base_url: str = GITHUB_API,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._sleep = sleep
        self._app_id = app_id
        self._private_key = private_key
        self._client = client or httpx.Client(base_url=base_url, timeout=15)
        self._tokens: dict[int, InstallationToken] = {}

    def _app_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {create_app_jwt(self._app_id, self._private_key)}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def list_installations(self) -> list[Installation]:
        resp = send_with_retry(
            lambda: self._client.get("/app/installations", headers=self._app_headers()),
            sleep=self._sleep,
            what="GET /app/installations",
        )
        resp.raise_for_status()
        return [Installation(id=i["id"], account=i["account"]["login"]) for i in resp.json()]

    def get_installation_token(self, installation_id: int) -> InstallationToken:
        """Return a valid token, from cache if it has enough life left."""
        cached = self._tokens.get(installation_id)
        if cached and self._seconds_left(cached) > REFRESH_MARGIN_SECONDS:
            return cached

        resp = send_with_retry(
            lambda: self._client.post(
                f"/app/installations/{installation_id}/access_tokens",
                headers=self._app_headers(),
            ),
            sleep=self._sleep,
            what="POST access_tokens",
        )
        resp.raise_for_status()
        data = resp.json()
        token = InstallationToken(
            token=data["token"],
            expires_at=datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00")),
        )
        self._tokens[installation_id] = token
        log.info("Fetched installation token for %s (expires %s)", installation_id, token.expires_at)
        return token

    @staticmethod
    def _seconds_left(token: InstallationToken) -> float:
        return (token.expires_at - datetime.now(timezone.utc)).total_seconds()
