from __future__ import annotations

import random

MAX_DELAY = 60.0


class Backoff:
    """Doubles the reconnect delay after each failure, with jitter."""

    def __init__(self) -> None:
        self._failures = 0

    def reset(self) -> None:
        self._failures = 0

    def next_delay(self) -> float:
        limit = min(2.0**self._failures, MAX_DELAY)
        self._failures = min(self._failures + 1, 10)
        return random.uniform(limit / 2, limit)
