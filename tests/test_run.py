from __future__ import annotations

import asyncio
import logging
import os
import signal
import threading
from collections.abc import Iterator
from typing import Any

import pytest

import veiled

from .support.fake_veiled import LANE_ID, OWNER_ID, ROLE_ID, ROOM_ID, TOKEN, USER_ID, FakeVeiled


class ServerThread:
    def __init__(self) -> None:
        self.server = FakeVeiled()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever)

    def __enter__(self) -> FakeVeiled:
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self.server.start(), self._loop).result(5)
        return self.server

    def __exit__(self, *_: object) -> None:
        asyncio.run_coroutine_threadsafe(self.server.stop(), self._loop).result(5)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)
        self._loop.close()


def test_run_logs_in_loads_rooms_and_calls_on_ready(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    seen: dict[str, Any] = {}
    with ServerThread() as server:
        client = veiled.Client(intents=veiled.Intents.default(), api_url=server.url)

        @client.event
        async def on_ready() -> None:
            assert client.user is not None
            seen.update(user=client.user, rooms=client.rooms, lane=client.get_lane(LANE_ID))
            await client.close()

        client.run(TOKEN, log_handler=None)

    assert (seen["user"].name, seen["user"].id, seen["user"].bot) == ("testbot", USER_ID, True)
    room = seen["rooms"][0]
    assert (room.id, room.name, room.owner_id, room.member_count) == (ROOM_ID, "First", OWNER_ID, 3)
    assert room.installed_permissions == veiled.Permissions(view_lanes=True, send_messages=True)
    assert room.default_role is not None
    assert room.default_role.id == ROLE_ID
    lane = seen["lane"]
    assert isinstance(lane, veiled.TextLane)
    assert (lane.name, lane.topic, lane.slowmode_delay, lane.room) == ("general", "Hello", 5, room)
    assert lane.category is not None
    assert lane.category.lanes == [lane]
    assert server.routes()[:3] == ["GET /bots/@me", "GET /bots/gateway", "GET /bots/@me/rooms"]
    assert all(request.authorization == f"Bot {TOKEN}" for request in server.requests)
    assert server.handshakes == [
        {"token": f"Bot {TOKEN}", "intents": veiled.Intents.default().value, "shard": [0, 1]}
    ]
    assert TOKEN not in caplog.text
    assert not [
        record for record in caplog.records if record.name == "asyncio" and record.levelno > logging.DEBUG
    ]


@pytest.fixture
def interruptible() -> Iterator[None]:
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, previous)


@pytest.mark.skipif(
    os.name == "nt", reason="SIGINT delivery to the running pytest process is not portable on Windows"
)
@pytest.mark.usefixtures("interruptible")
def test_ctrl_c_stops_the_bot() -> None:
    with ServerThread() as server:
        client = veiled.Client(intents=veiled.Intents.default(), api_url=server.url)

        @client.event
        async def on_ready() -> None:
            os.kill(os.getpid(), signal.SIGINT)

        client.run(TOKEN, log_handler=None)
        assert client.is_closed()


def test_run_raises_when_the_token_is_rejected() -> None:
    with ServerThread() as server:
        server.reply("GET /bots/@me", {"error": "Invalid bot token."}, status=401)
        client = veiled.Client(intents=veiled.Intents.default(), api_url=server.url)
        with pytest.raises(veiled.LoginFailure):
            client.run(TOKEN, log_handler=None)
        assert client.is_closed()
