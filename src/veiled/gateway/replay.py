from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Awaitable, Callable

from ..errors import ConnectionClosed
from .event import Acknowledge, GatewayEvent

_log = logging.getLogger(__name__)

REMEMBERED_EVENTS = 10_000
ACK_RETRY_DELAYS = (1.0, 5.0)


class ReplayGuard:
    """Handles each event ID once and acknowledges a replayed event after its handlers finish."""

    def __init__(self, handle: Callable[[GatewayEvent], Awaitable[None]]) -> None:
        self._handle = handle
        self._seen: OrderedDict[str, asyncio.Event] = OrderedDict()

    async def process(self, event: GatewayEvent, acknowledge: Acknowledge) -> None:
        if event.id is None:
            await self._handle(event)
            return
        finished = self._seen.get(event.id)
        if finished is None:
            await self._handle_first(event.id, event)
        else:
            await finished.wait()
        if event.replayed:
            await self._acknowledge(event.id, acknowledge)

    async def _handle_first(self, event_id: str, event: GatewayEvent) -> None:
        finished = self._seen[event_id] = asyncio.Event()
        if len(self._seen) > REMEMBERED_EVENTS:
            self._seen.popitem(last=False)
        try:
            await self._handle(event)
        finally:
            finished.set()

    async def _acknowledge(self, event_id: str, acknowledge: Acknowledge) -> None:
        for delay in (*ACK_RETRY_DELAYS, None):
            try:
                await acknowledge(event_id)
                return
            except ConnectionClosed as error:
                if delay is None:
                    _log.error("Replay stops until the next connection: %s", error.reason)
                    return
                _log.warning("Event %s is not acknowledged yet: %s", event_id, error.reason)
            await asyncio.sleep(delay)
