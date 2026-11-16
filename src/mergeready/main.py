import logging

from mergeready.config import load_settings
from mergeready.logging_setup import setup_logging

log = logging.getLogger(__name__)


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    log.info("MergeReady starting")
    log.info("app_id=%s", settings.github_app_id)
    log.info("private_key_path=%s (exists=%s)",
             settings.github_app_private_key_path,
             settings.github_app_private_key_path.is_file())
    log.info("poll_interval_seconds=%s", settings.poll_interval_seconds)


if __name__ == "__main__":
    main()
