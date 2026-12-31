from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ..errors import ConnectionClosed, HTTPException, RateLimited, RequestFailed
from .backoff import Backoff
from .event import Acknowledge, GatewayEvent, Receive
from .replay import ReplayGuard
from .transport import SocketTransport

_log = logging.getLogger(__name__)

STABLE_SECONDS = 60.0
FATAL_STATUSES = (401, 403, 404)


@dataclass(frozen=True, slots=True)
class GatewayHooks:
    """The callbacks that connect the gateway to the client."""

    open: Callable[[Receive], Awaitable[SocketTransport]]
    load: Callable[[], Awaitable[None]]
    handle: Callable[[GatewayEvent], Awaitable[None]]
    on_connect: Callable[[], None]
    on_loaded: Callable[[], None]
    on_disconnect: Callable[[], None]


class GatewayConnection:
    """Keeps the gateway connected. Events wait until the cache is loaded."""

    def __init__(self, hooks: GatewayHooks, *, shard_id: int) -> None:
        self._hooks = hooks
        self._shard_id = shard_id
        self._guard = ReplayGuard(hooks.handle)
        self._loaded = asyncio.Event()
        self._tasks: set[asyncio.Task[None]] = set()

    async def run(self, *, reconnect: bool) -> None:
        backoff = Backoff()
        try:
            while True:
                error = await self._connect_once(backoff)
                if not reconnect:
                    raise error
                delay = backoff.next_delay()
                _log.warning("%s The next connection attempt is in %.1f seconds.", error, delay)
                await asyncio.sleep(delay)
        finally:
            for task in self._tasks:
                task.cancel()
            if self._tasks:
                await asyncio.wait(self._tasks)

    async def _connect_once(self, backoff: Backoff) -> Exception:
        try:
            transport = await self._hooks.open(self._receive)
            self._hooks.on_connect()
            try:
                await self._run_session(transport, backoff)
            finally:
                self._loaded.clear()
                await transport.close()
                self._hooks.on_disconnect()
        except (ConnectionClosed, RateLimited, RequestFailed, HTTPException) as error:
            if isinstance(error, HTTPException) and error.status in FATAL_STATUSES:
                raise
            return error
        return ConnectionClosed("the connection was lost", shard_id=self._shard_id)

    async def _run_session(self, transport: SocketTransport, backoff: Backoff) -> None:
        clock = asyncio.get_running_loop().time
        opened_at = clock()
        if not await self._load(transport):
            return
        self._hooks.on_loaded()
        self._loaded.set()
        await transport.wait_closed()
        if clock() - opened_at >= STABLE_SECONDS:
            backoff.reset()

    async def _load(self, transport: SocketTransport) -> bool:
        load = asyncio.ensure_future(self._hooks.load())
        closed = asyncio.create_task(transport.wait_closed())
        try:
            await asyncio.wait({load, closed}, return_when=asyncio.FIRST_COMPLETED)
            if closed.done():
                return False
            await load
            return True
        finally:
            load.cancel()
            closed.cancel()
            await asyncio.wait({load, closed})

    def _receive(self, event: GatewayEvent, acknowledge: Acknowledge) -> None:
        task = asyncio.create_task(self._process(event, acknowledge))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _process(self, event: GatewayEvent, acknowledge: Acknowledge) -> None:
        await self._loaded.wait()
        try:
            await self._guard.process(event, acknowledge)
        except Exception:
            _log.exception("The client could not process the %s event.", event.name)
