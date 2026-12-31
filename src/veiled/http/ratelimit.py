from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from typing import TypeVar

from ..errors import HTTPException, RateLimited
from .route import Route

_log = logging.getLogger(__name__)
T = TypeVar("T")

MAX_RETRIES = 5


class _Bucket:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.blocked_until = 0.0


class RateLimiter:
    """Sends requests, waits for ``Retry-After`` and repeats only requests that Veiled answered with 429."""

    def __init__(self, max_wait: float | None) -> None:
        self._max_wait = max_wait
        self._buckets: dict[str, _Bucket] = {}

    async def run(self, route: Route, send: Callable[[], Awaitable[T]]) -> T:
        bucket = self._buckets.setdefault(route.key, _Bucket())
        async with bucket.lock if route.serial else nullcontext():
            return await self._send(bucket, route, send)

    async def _send(self, bucket: _Bucket, route: Route, send: Callable[[], Awaitable[T]]) -> T:
        clock = asyncio.get_running_loop().time
        retries = 0
        while True:
            while (wait := bucket.blocked_until - clock()) > 0:
                await asyncio.sleep(wait)
            try:
                return await send()
            except HTTPException as error:
                if error.status != 429 or error.retry_after is None or retries >= MAX_RETRIES:
                    raise
                if self._max_wait is not None and error.retry_after > self._max_wait:
                    raise RateLimited(error.retry_after) from error
                retries += 1
                bucket.blocked_until = max(bucket.blocked_until, clock() + error.retry_after)
                _log.warning(
                    "Veiled limits %s. The next attempt is in %.2f seconds.", route.key, error.retry_after
                )
