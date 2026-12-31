from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Protocol

from yarl import URL

from .errors import ConnectionClosed, GatewayNotFound, HTTPException, LoginFailure, PrivilegedIntentsRequired
from .gateway import GatewayConnection, GatewayEvent, GatewayHooks, SocketTransport
from .gateway.event import Receive
from .http import HTTPClient, Route
from .intents import Intents
from .payload import Payload, read_str
from .sharding import Shard
from .state import ConnectionState, EventRouter, Feed, InteractionEvents, LaneEvents, RoomCache, RoomLoader
from .state.sync import Emission

_log = logging.getLogger(__name__)


class Dispatch(Protocol):
    def __call__(self, name: str, /, *args: object) -> list[asyncio.Task[None]]: ...


class Session:
    """Connects the gateway, the room cache and the event handlers of one logged-in client."""

    def __init__(
        self,
        *,
        state: ConnectionState,
        token: str,
        intents: int,
        shard: Shard,
        cache: RoomCache,
        interactions: InteractionEvents,
        gateway_url: str | None,
        dispatch: Dispatch,
        on_ready: Callable[[], None],
    ) -> None:
        self._http = state.http
        self._token = token
        self._intents = intents
        self._shard = shard
        self._gateway_url = gateway_url
        self._dispatch = dispatch
        self._on_ready = on_ready
        self._loader = RoomLoader(state.http, cache, shard, with_members=Intents(intents).members)
        self._router = EventRouter(
            self._loader, LaneEvents(state, cache, self._loader), interactions, Feed(state, cache)
        )
        self._ready = False
        self._missed: list[Emission] = []

    async def run(self, *, reconnect: bool) -> None:
        hooks = GatewayHooks(
            open=self._open,
            load=self._load,
            handle=self._handle,
            on_connect=lambda: self._announce("connect"),
            on_loaded=self._on_loaded,
            on_disconnect=lambda: self._announce("disconnect"),
        )
        await GatewayConnection(hooks, shard_id=self._shard.id).run(reconnect=reconnect)

    async def _open(self, receive: Receive) -> SocketTransport:
        url = self._gateway_url or await self._discover_gateway()
        transport = SocketTransport(
            url, token=self._token, intents=self._intents, shard=self._shard, receive=receive
        )
        try:
            await transport.open()
        except ConnectionClosed as error:
            if "privileged gateway intent" in error.reason:
                raise PrivilegedIntentsRequired(self._shard.id) from error
            if "Invalid bot token" in error.reason:
                await fetch_identity(self._http)
            raise
        return transport

    async def _discover_gateway(self) -> str:
        address = read_str(_as_object(await self._http.request(Route("GET", "/bots/gateway"))), "url")
        if self._http.api_url.scheme == "https" and URL(address).scheme not in ("https", "wss"):
            raise GatewayNotFound(
                "The API returned a gateway address without TLS. Set gateway_url to connect."
            )
        return address

    async def _load(self) -> None:
        self._missed += await self._loader.load_all()

    def _on_loaded(self) -> None:
        missed, self._missed = self._missed, []
        if self._ready:
            self._dispatch("resumed")
            for name, args in missed:
                self._dispatch(name, *args)
            return
        self._ready = True
        self._on_ready()
        self._dispatch("ready")

    async def _handle(self, event: GatewayEvent) -> None:
        if event.name == "BOT_GATEWAY_REPLAY_GAP":
            _log.warning("Veiled no longer has some missed events: %s", event.payload.get("reason"))
        try:
            emissions = await self._router.route(event)
        except Exception:
            _log.exception("The room cache could not apply %s and may be outdated.", event.name)
            emissions = []
        tasks = self._dispatch("socket_event", event.name, event.payload)
        for name, args in emissions:
            tasks += self._dispatch(name, *args)
        if tasks:
            await asyncio.wait(tasks)

    def _announce(self, name: str) -> None:
        self._dispatch(name)


async def fetch_identity(http: HTTPClient) -> Payload:
    try:
        return _as_object(await http.request(Route("GET", "/bots/@me")))
    except HTTPException as error:
        if error.status == 401:
            raise LoginFailure("Veiled rejected the bot token.") from error
        raise


def _as_object(body: object) -> Payload:
    return body if isinstance(body, dict) else {}
