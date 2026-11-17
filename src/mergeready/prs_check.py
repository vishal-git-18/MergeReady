"""Manual check for feature 1.6: list open PRs on every repo the App can see.

Run with: uv run python -m mergeready.prs_check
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
        for repo in client.list_repos(inst.id):
            prs = client.list_open_prs(inst.id, repo.full_name)
            log.info("%s: %d open PR(s)", repo.full_name, len(prs))
            for pr in prs:
                log.info(
                    "  #%s %r by %s  %s -> %s  sha=%s draft=%s",
                    pr.number, pr.title, pr.author, pr.head_ref, pr.base_ref,
                    pr.head_sha[:7], pr.draft,
                )


if __name__ == "__main__":
    main()
