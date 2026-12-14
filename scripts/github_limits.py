"""Interpret GitHub primary and secondary rate limits for CLI tools."""

import re
import time


def rate_delay(response: str, consecutive: int = 0) -> float | None:
    """Respect the affected GitHub API bucket and secondary-limit advice."""
    headers = {
        key.lower(): int(value)
        for key, value in re.findall(
            r"^(retry-after|x-ratelimit-remaining|x-ratelimit-reset):[ \t]*(\d+)[ \t]*\r?$",
            response,
            re.I | re.M,
        )
    }
    exhausted = headers.get("x-ratelimit-remaining") == 0
    delay = headers.get("retry-after", 0)
    if exhausted and "x-ratelimit-reset" in headers:
        delay = max(delay, headers["x-ratelimit-reset"] - time.time())
    if delay > 0:
        return delay
    if exhausted or re.search(
        r"HTTP(?:/[\d.]+)? 429\b|(?:secondary |API )rate limit", response, re.I
    ):
        return 60 * 2 ** min(consecutive, 4)
    return None
