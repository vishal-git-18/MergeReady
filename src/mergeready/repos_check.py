"""Manual check for feature 1.5: list the repos the App can see.

Run with: uv run python -m mergeready.repos_check
"""

import logging

from mergeready.config import load_settings
from mergeready.github_auth import GitHubAuth
from mergeready.github_client import GitHubClient
from mergeready.logging_setup import setup_logging

log = logging.getLogger(__name__)


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    auth = GitHubAuth(settings.github_app_id, settings.github_app_private_key_path.read_text())
    client = GitHubClient(auth)

    for inst in auth.list_installations():
        repos = client.list_repos(inst.id)
        log.info("Installation on '%s' can see %d repo(s):", inst.account, len(repos))
        for r in repos:
            log.info("  %s (github_id=%s)", r.full_name, r.github_id)


if __name__ == "__main__":
    main()
