import logging
import threading

from mergeready.config import load_settings
from mergeready.db import make_engine, make_session_factory
from mergeready.github_auth import GitHubAuth
from mergeready.github_client import GitHubClient
from mergeready.logging_setup import setup_logging
from mergeready.poller import install_signal_handlers, run_loop
from mergeready.sync import sync_once

log = logging.getLogger(__name__)


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    log.info("MergeReady starting (app_id=%s, poll every %ss)",
             settings.github_app_id, settings.poll_interval_seconds)

    # Anything misconfigured (missing .pem, bad settings) fails here, at startup,
    # instead of being retried forever inside the loop.
    auth = GitHubAuth(settings.github_app_id, settings.github_app_private_key_path.read_text())
    client = GitHubClient(auth)
    session_factory = make_session_factory(make_engine(settings))

    stop = threading.Event()
    install_signal_handlers(stop)
    run_loop(
        lambda: sync_once(auth, client, session_factory),
        settings.poll_interval_seconds,
        stop,
    )


if __name__ == "__main__":
    main()
