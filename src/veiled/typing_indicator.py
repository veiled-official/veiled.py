from __future__ import annotations

import asyncio
import logging
from collections.abc import Generator
from types import TracebackType
from typing import TYPE_CHECKING, Any

from .errors import VeiledException
from .http import Route

if TYPE_CHECKING:
    from .http import HTTPClient

_log = logging.getLogger(__name__)

REPEAT_SECONDS = 8.0


class Typing:
    """Shows that the bot types. Await it once, or use it with ``async with`` to keep it visible."""

    def __init__(self, http: HTTPClient, lane_id: int) -> None:
        self._http = http
        self._route = Route("POST", "/lanes/{lane_id}/typing", lane_id=lane_id)
        self._task: asyncio.Task[None] | None = None

    def __await__(self) -> Generator[Any, None, None]:
        return self._send().__await__()

    async def __aenter__(self) -> None:
        await self._send()
        self._task = asyncio.create_task(self._repeat())

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        if self._task:
            self._task.cancel()

    async def _send(self) -> None:
        await self._http.request(self._route)

    async def _repeat(self) -> None:
        try:
            while True:
                await asyncio.sleep(REPEAT_SECONDS)
                await self._send()
        except VeiledException as error:
            _log.warning("The typing indicator stopped: %s", error)
