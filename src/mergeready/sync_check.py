"""Manual check for feature 1.7: run one sync pass (GitHub -> MySQL).

Run with: uv run python -m mergeready.sync_check
Run it twice: the second run should report prs_new=0.
"""

from mergeready.config import load_settings
from mergeready.db import make_engine, make_session_factory
from mergeready.github_auth import GitHubAuth
from mergeready.github_client import GitHubClient
from mergeready.logging_setup import setup_logging
from mergeready.sync import sync_once


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    auth = GitHubAuth(settings.github_app_id, settings.github_app_private_key_path.read_text())
    sync_once(auth, GitHubClient(auth), make_session_factory(make_engine(settings)))


if __name__ == "__main__":
    main()
