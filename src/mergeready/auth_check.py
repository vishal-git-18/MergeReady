"""Manual check for feature 1.4: can we authenticate as the GitHub App?

Run with: uv run python -m mergeready.auth_check
Never prints the JWT or the token itself, only metadata.
"""

import logging

import httpx

from mergeready.config import load_settings
from mergeready.github_auth import GitHubAuth
from mergeready.logging_setup import setup_logging

log = logging.getLogger(__name__)


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    private_key = settings.github_app_private_key_path.read_text()
    auth = GitHubAuth(settings.github_app_id, private_key)

    try:
        installations = auth.list_installations()
    except httpx.HTTPStatusError as e:
        log.error("GitHub rejected the App JWT (%s): %s", e.response.status_code, e.response.text)
        raise SystemExit(1)

    if not installations:
        log.error("Authenticated as the App, but it is not installed on any account/repo yet.")
        raise SystemExit(1)

    for inst in installations:
        token = auth.get_installation_token(inst.id)
        log.info(
            "Installation %s on '%s': token OK, expires %s",
            inst.id,
            inst.account,
            token.expires_at.isoformat(),
        )


if __name__ == "__main__":
    main()
