from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
import socketio
from socketio.exceptions import SocketIOError

from ..errors import ConnectionClosed
from ..sharding import Shard
from .event import GatewayEvent, Receive

CONNECT_TIMEOUT = 30.0
ACK_TIMEOUT = 15.0
CLOSE_TIMEOUT = 10.0

_socket_log = logging.getLogger("veiled.gateway.socketio")
_socket_log.setLevel(logging.CRITICAL)


class SocketTransport:
    """One Socket.IO connection to the Veiled gateway. It never reconnects."""

    def __init__(self, url: str, *, token: str, intents: int, shard: Shard, receive: Receive) -> None:
        self._url = url
        self._auth = {"token": f"Bot {token}", "intents": intents, "shard": [shard.id, shard.count]}
        self._shard = shard
        self._receive = receive
        self._answer: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
        self._closed: asyncio.Task[None] | None = None
        self._socket = socketio.AsyncClient(
            reconnection=False,
            handle_sigint=False,
            logger=_socket_log,
            engineio_logger=_socket_log,
            websocket_extra_options={"max_msg_size": 0},
        )
        self._socket.on("connect", self._on_connect)
        self._socket.on("connect_error", self._on_refusal)
        self._socket.on("*", self._on_event)

    async def open(self) -> None:
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                await self._socket.connect(self._url, auth=self._auth, transports=["websocket"], wait=False)
                self._closed = asyncio.create_task(self._socket.eio.wait())
                outcomes: set[asyncio.Future[Any]] = {self._answer, self._closed}
                await asyncio.wait(outcomes, return_when=asyncio.FIRST_COMPLETED)
        except TimeoutError as error:
            await self.close()
            raise self._failure("the connection attempt timed out") from error
        except (SocketIOError, aiohttp.ClientError, OSError) as error:
            await self.close()
            raise self._failure(str(error) or type(error).__name__) from error
        except BaseException:
            await self.close()
            raise
        refusal = self._answer.result() if self._answer.done() else "the server closed the connection"
        if refusal is not None:
            await self.close()
            raise self._failure(refusal)

    async def wait_closed(self) -> None:
        if self._closed is not None:
            await asyncio.wait({self._closed})

    async def acknowledge(self, event_id: str) -> None:
        try:
            result = await self._socket.call("gateway:ack", {"eventId": event_id}, timeout=ACK_TIMEOUT)
        except SocketIOError as error:
            if self.closed:
                return
            raise self._failure(f"no answer to the acknowledgement of event {event_id}") from error
        if not isinstance(result, dict) or result.get("success") is not True:
            reason = result.get("error") if isinstance(result, dict) else None
            raise self._failure(str(reason or f"the acknowledgement of event {event_id} was refused"))

    @property
    def closed(self) -> bool:
        return self._closed is None or self._closed.done()

    async def close(self) -> None:
        try:
            async with asyncio.timeout(CLOSE_TIMEOUT):
                await self._socket.disconnect()
                await self.wait_closed()
        except (SocketIOError, aiohttp.ClientError, OSError):
            _socket_log.debug("The connection did not close cleanly.")
        finally:
            if self._closed is not None:
                self._closed.cancel()

    def _on_connect(self) -> None:
        self._resolve(None)

    def _on_refusal(self, data: object = None) -> None:
        message = data.get("message") if isinstance(data, dict) else data
        self._resolve(str(message or "the gateway refused the connection"))

    def _resolve(self, refusal: str | None) -> None:
        if not self._answer.done():
            self._answer.set_result(refusal)

    def _on_event(self, name: str, payload: object = None, *_: object) -> None:
        self._receive(GatewayEvent(name, payload if isinstance(payload, dict) else {}), self.acknowledge)

    def _failure(self, reason: str) -> ConnectionClosed:
        return ConnectionClosed(reason, shard_id=self._shard.id)
