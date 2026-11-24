"""Retry temporary HTTP failures with exponential backoff and jitter."""

import logging
import random
import time
from collections.abc import Callable

import httpx

log = logging.getLogger(__name__)

# Server-side hiccups worth retrying. Client errors (401, 404, 422...) would fail
# identically every time, and rate limits (403/429) are handled separately.
RETRYABLE_STATUS = {500, 502, 503, 504}
MAX_RETRIES = 3  # so up to 4 attempts in total
BASE_DELAY_SECONDS = 1.0  # waits grow 1s, 2s, 4s (each randomly varied by +-50%)


def send_with_retry(
    send: Callable[[], httpx.Response],
    *,
    retries: int = MAX_RETRIES,
    base_delay: float = BASE_DELAY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    what: str = "request",
) -> httpx.Response:
    """Call send() until it succeeds or retries run out.

    Returns the last response even if it is a 5xx (the caller's raise_for_status turns
    that into an error). Network errors are re-raised once retries are exhausted.
    """
    for attempt in range(retries + 1):
        last_attempt = attempt == retries
        try:
            resp = send()
        except httpx.TransportError as e:  # connect failure, timeout, connection reset...
            if last_attempt:
                raise
            reason = type(e).__name__
        else:
            if resp.status_code not in RETRYABLE_STATUS or last_attempt:
                return resp
            reason = f"HTTP {resp.status_code}"

        delay = base_delay * 2**attempt * random.uniform(0.5, 1.5)
        log.warning(
            "%s failed (%s); retry %d/%d in %.1fs", what, reason, attempt + 1, retries, delay
        )
        sleep(delay)
    raise AssertionError("unreachable")  # the loop always returns or raises
