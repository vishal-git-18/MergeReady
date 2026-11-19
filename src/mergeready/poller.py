"""The poll loop: run a sync every N seconds, forever, until told to stop."""

import logging
import signal
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)


def run_loop(
    sync: Callable[[], object],
    interval_seconds: float,
    stop: threading.Event,
    max_cycles: int | None = None,
) -> None:
    """Call sync() repeatedly. An error in one cycle is logged and the loop carries on.

    stop.wait() is used instead of time.sleep() so a shutdown request ends the wait
    immediately. max_cycles exists for tests.
    """
    cycles = 0
    consecutive_failures = 0
    while not stop.is_set():
        started = time.monotonic()
        try:
            sync()
            if consecutive_failures:
                log.info("Recovered after %d failed cycle(s)", consecutive_failures)
            consecutive_failures = 0
        except Exception:
            consecutive_failures += 1
            # log.exception includes the traceback; the loop must never die from one bad cycle
            log.exception("Poll cycle failed (%d in a row); will retry", consecutive_failures)

        cycles += 1
        if max_cycles is not None and cycles >= max_cycles:
            return
        elapsed = time.monotonic() - started
        log.info("Cycle took %.1fs; next poll in %.0fs", elapsed, interval_seconds)
        stop.wait(interval_seconds)
    log.info("Stop requested; poller exiting")


def install_signal_handlers(stop: threading.Event) -> None:
    """Ctrl+C or a termination signal (e.g. docker stop) sets the stop flag."""

    def handler(signum: int, frame: object) -> None:
        log.info("Received signal %s, shutting down", signum)
        stop.set()

    signal.signal(signal.SIGINT, handler)
    signal.signal(signal.SIGTERM, handler)
