from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import socketio
from aiohttp import web

APPLICATION_ID = "1585084524134400000"
TOKEN = f"{APPLICATION_ID}.secret_secret_secret_secret_secret_secret"
CREATED_AT = "2026-12-23T00:00:00.000Z"


def snowflake(sequence: int, *, shard: int = 0) -> int:
    return ((397134446592 + shard) << 22) + sequence


USER_ID = snowflake(1)
OWNER_ID = snowflake(2)
ROOM_ID = snowflake(10)
CATEGORY_ID = snowflake(11)
LANE_ID = snowflake(12)
ROLE_ID = snowflake(13)


def room_data(room_id: int = ROOM_ID, name: str = "First") -> dict[str, Any]:
    return {
        "id": str(room_id),
        "name": name,
        "icon": None,
        "banner": None,
        "ownerId": str(OWNER_ID),
        "createdAt": CREATED_AT,
        "_count": {"RoomMember": 3},
        "permissions": "3072",
    }


def lane_data(lane_id: int, name: str, kind: str = "TEXT", **extra: Any) -> dict[str, Any]:
    return {
        "id": str(lane_id),
        "name": name,
        "type": kind,
        "topic": None,
        "position": 0,
        "parentId": None,
        "isNSFW": False,
        "slowmode": 0,
        "createdAt": CREATED_AT,
        **extra,
    }


def role_data(role_id: int = ROLE_ID, name: str = "@everyone", **extra: Any) -> dict[str, Any]:
    return {
        "id": str(role_id),
        "name": name,
        "color": 0,
        "position": 0,
        "permissions": "1024",
        "isEveryone": name == "@everyone",
        "isManaged": False,
        "isMentionable": True,
        "hoist": False,
        "createdAt": CREATED_AT,
        **extra,
    }


@dataclass
class Reply:
    body: Any
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    wait: asyncio.Event | None = None


@dataclass
class Seen:
    route: str
    authorization: str | None
    body: Any


class FakeVeiled:
    """A Veiled server for tests, with real HTTP and real Socket.IO."""

    def __init__(self) -> None:
        self.requests: list[Seen] = []
        self.replies: dict[str, list[Reply]] = {}
        self.handshakes: list[Any] = []
        self.sockets: list[str] = []
        self.disconnected: list[str] = []
        self.acknowledged: list[str] = []
        self.ack_answers: list[dict[str, Any]] = []
        self.refusals: list[str] = []
        self.on_connect: Callable[[str], Awaitable[None]] | None = None
        self.url = ""
        self._socket = socketio.AsyncServer(async_mode="aiohttp", logger=False, engineio_logger=False)
        self._socket.on("connect", self._connect)
        self._socket.on("disconnect", self._disconnect)
        self._socket.on("gateway:ack", self._acknowledge)
        self._app = web.Application()
        self._app.router.add_route("*", "/api/v1/{path:.*}", self._answer)
        self._socket.attach(self._app)
        self._runner = web.AppRunner(self._app, shutdown_timeout=0.1)
        self._seed()

    async def start(self) -> FakeVeiled:
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.url = f"http://127.0.0.1:{self._runner.addresses[0][1]}"
        self.reply("GET /bots/gateway", {"url": self.url.replace("http", "ws"), "transport": "socket.io"})
        return self

    async def stop(self) -> None:
        await self._socket.shutdown()
        await self._runner.cleanup()
        for task in asyncio.all_tasks():
            if "_send_ping" in repr(task.get_coro()):
                task.cancel()
        await asyncio.sleep(0)

    def reply(self, route: str, body: Any, **extra: Any) -> None:
        self.replies[route] = [Reply(body, **extra)]

    def reply_once(self, route: str, body: Any, **extra: Any) -> None:
        self.replies[route].insert(0, Reply(body, **extra))

    def routes(self) -> list[str]:
        return [seen.route for seen in self.requests]

    async def emit(self, event: str, payload: dict[str, Any], *, to: str | None = None) -> None:
        await self._socket.emit(event, payload, to=to or self.sockets[-1])

    async def drop(self) -> None:
        await self._socket.disconnect(self.sockets[-1])

    def seed_room(self, room_id: int, lanes: list[dict[str, Any]], roles: list[dict[str, Any]]) -> None:
        self.reply(f"GET /rooms/{room_id}/lanes", {"success": True, "lanes": lanes})
        self.reply(f"GET /rooms/{room_id}/roles", {"success": True, "roles": roles})

    def _seed(self) -> None:
        self.reply(
            "GET /bots/@me",
            {
                "user": {"id": str(USER_ID), "username": "testbot", "displayName": "Test Bot", "isBot": True},
                "application": {"id": APPLICATION_ID, "name": "Test App", "description": None},
            },
        )
        self.reply("GET /bots/@me/rooms", {"rooms": [room_data()]})
        self.seed_room(
            ROOM_ID,
            [
                lane_data(CATEGORY_ID, "Talk", "CATEGORY"),
                lane_data(
                    LANE_ID, "general", topic="Hello", position=1, parentId=str(CATEGORY_ID), slowmode=5
                ),
            ],
            [role_data()],
        )

    async def _answer(self, request: web.Request) -> web.Response:
        route = f"{request.method} /{request.match_info['path']}"
        raw = await request.text()
        self.requests.append(
            Seen(route, request.headers.get("Authorization"), json.loads(raw) if raw else None)
        )
        replies = self.replies.get(route, [Reply({"error": "Not found"}, 404)])
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if reply.wait:
            await reply.wait.wait()
        return web.json_response(reply.body, status=reply.status, headers=reply.headers)

    async def _connect(self, sid: str, _environ: Any, auth: Any) -> None:
        self.handshakes.append(auth)
        if self.refusals:
            raise socketio.exceptions.ConnectionRefusedError(self.refusals.pop(0))
        self.sockets.append(sid)
        if self.on_connect:
            self._socket.start_background_task(self.on_connect, sid)

    async def _disconnect(self, sid: str, _reason: str) -> None:
        self.disconnected.append(sid)

    async def _acknowledge(self, _sid: str, data: dict[str, Any]) -> dict[str, Any]:
        self.acknowledged.append(data["eventId"])
        return self.ack_answers.pop(0) if self.ack_answers else {"success": True}
