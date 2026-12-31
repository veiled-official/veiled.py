from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

from .conftest import RecordingClient, eventually, running
from .support.fake_veiled import LANE_ID, ROOM_ID, TOKEN, FakeVeiled, lane_data, room_data, snowflake


def replayed(event_id: str, **extra: Any) -> dict[str, Any]:
    return {"gateway_event_id": event_id, "gateway_event_replayed": True, **extra}


def live(event_id: str) -> dict[str, Any]:
    return {"gateway_event_id": event_id, "gateway_event_replayed": False}


async def test_reconnect_dispatches_resumed_and_missed_changes(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    joined = []

    @client.event
    async def on_room_join(room: Any) -> None:
        joined.append(room.name)

    async with running(client):
        second = snowflake(20)
        server.reply("GET /bots/@me/rooms", {"rooms": [room_data(), room_data(second, "Second")]})
        server.seed_room(second, [], [])
        await server.drop()
        await eventually(lambda: joined)
        assert client.names() == ["ready", "resumed"]
        assert joined == ["Second"]
        assert len(client.rooms) == 2
        assert len(server.handshakes) == 2


async def test_connection_that_ends_during_the_load_is_replaced(server: FakeVeiled) -> None:
    release = asyncio.Event()
    server.reply_once("GET /bots/@me/rooms", {"rooms": []}, wait=release)
    client = RecordingClient(server)
    async with client:
        bot = asyncio.create_task(client.start(TOKEN))
        await eventually(lambda: "GET /bots/@me/rooms" in server.routes())
        assert not client.is_ready()
        await server.drop()
        await eventually(client.is_ready)
        assert len(server.handshakes) == 2
        assert len(client.rooms) == 1
        release.set()
    await asyncio.wait_for(bot, 5)


async def test_events_wait_until_the_rooms_are_loaded(server: FakeVeiled) -> None:
    async def greet(sid: str) -> None:
        await server.emit("EARLY", replayed("early"), to=sid)

    server.on_connect = greet
    release = asyncio.Event()
    rooms = server.replies["GET /bots/@me/rooms"][0]
    rooms.wait = release
    client = RecordingClient(server)
    async with client:
        bot = asyncio.create_task(client.start(TOKEN))
        await eventually(lambda: server.sockets)
        await asyncio.sleep(0.1)
        assert client.seen == []
        assert server.acknowledged == []
        release.set()
        await eventually(lambda: server.acknowledged)
        assert client.names() == ["ready", "EARLY"]
    await asyncio.wait_for(bot, 5)


async def test_replayed_event_is_acknowledged_after_all_handlers_finish(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    release = asyncio.Event()

    @client.event
    async def on_socket_event(name: str, payload: dict[str, Any]) -> None:
        client.seen.append((name, payload))
        await release.wait()

    async with running(client):
        await server.emit("THING", replayed("e1", value=1))
        await eventually(lambda: "THING" in client.names())
        await asyncio.sleep(0.05)
        assert server.acknowledged == []
        release.set()
        await eventually(lambda: server.acknowledged == ["e1"])


async def test_duplicate_replayed_event_runs_handlers_once(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    async with running(client):
        await server.emit("THING", replayed("e1"))
        await server.emit("THING", replayed("e1"))
        await eventually(lambda: server.acknowledged == ["e1", "e1"])
        await server.drop()
        await eventually(lambda: "resumed" in client.names())
        await server.emit("THING", replayed("e1"))
        await eventually(lambda: len(server.acknowledged) == 3)
        assert client.names().count("THING") == 1


async def test_live_event_is_not_acknowledged_but_its_replay_is(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    async with running(client):
        await server.emit("THING", live("e1"))
        await eventually(lambda: "THING" in client.names())
        assert server.acknowledged == []
        await server.emit("THING", replayed("e1"))
        await eventually(lambda: server.acknowledged == ["e1"])
        assert client.names().count("THING") == 1


async def test_handler_that_raises_is_reported_and_acknowledged(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    reported = []

    @client.event
    async def on_socket_event(_name: str, _payload: dict[str, Any]) -> None:
        raise RuntimeError("broken handler")

    @client.event
    async def on_error(event: str, *args: Any) -> None:
        reported.append((event, args[0]))

    async with running(client) as bot:
        await server.emit("THING", replayed("e1"))
        await eventually(lambda: server.acknowledged == ["e1"])
        assert reported == [("on_socket_event", "THING")]
        assert not bot.done()


async def test_default_on_error_logs_the_traceback(
    server: FakeVeiled, caplog: pytest.LogCaptureFixture
) -> None:
    client = RecordingClient(server)

    @client.event
    async def on_ready() -> None:
        raise RuntimeError("broken handler")

    async with running(client):
        await eventually(lambda: "on_ready" in caplog.text)
    assert "RuntimeError: broken handler" in caplog.text


async def test_refused_acknowledgement_is_repeated(server: FakeVeiled) -> None:
    server.ack_answers = [{"success": False, "error": "Busy"}]
    async with running(RecordingClient(server)):
        await server.emit("THING", replayed("e1"))
        await eventually(lambda: server.acknowledged == ["e1", "e1"])


async def test_replay_gap_is_logged(server: FakeVeiled, caplog: pytest.LogCaptureFixture) -> None:
    client = RecordingClient(server)
    async with running(client):
        await server.emit("BOT_GATEWAY_REPLAY_GAP", {"availableSince": None, "reason": "retention"})
        await eventually(lambda: "BOT_GATEWAY_REPLAY_GAP" in client.names())
    assert "retention" in caplog.text


async def test_clean_shutdown_leaves_no_tasks(server: FakeVeiled, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    before = asyncio.all_tasks()
    client = RecordingClient(server)
    async with running(client):
        await server.emit("THING", live("e1"))
        await eventually(lambda: "THING" in client.names())
    assert client.is_closed()
    await eventually(lambda: server.disconnected == server.sockets)
    left = [
        task for task in asyncio.all_tasks() - before if "/veiled/" in repr(task) or "client" in repr(task)
    ]
    assert left == []
    assert TOKEN not in caplog.text
    await client.close()


async def test_close_while_the_client_waits_to_reconnect(
    server: FakeVeiled, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veiled.gateway.backoff.MAX_DELAY", 60)
    monkeypatch.setattr("veiled.gateway.backoff.Backoff.next_delay", lambda _: 60.0)
    async with running(RecordingClient(server)):
        await server.drop()
        await asyncio.sleep(0.05)


async def test_close_from_a_replayed_event_handler(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    finished = asyncio.Event()

    @client.event
    async def on_socket_event(_name: str, _payload: dict[str, Any]) -> None:
        await client.close()
        finished.set()

    async with running(client) as bot:
        await server.emit("THING", replayed("e1"))
        await asyncio.wait_for(bot, 5)
        await asyncio.wait_for(finished.wait(), 5)
    assert server.acknowledged == []


async def test_cancelled_start_raises_cancelled_error(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    async with client:
        bot = asyncio.create_task(client.start(TOKEN))
        await eventually(client.is_ready)
        bot.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bot


async def test_lane_event_with_a_failed_reload_still_arrives(
    server: FakeVeiled, caplog: pytest.LogCaptureFixture
) -> None:
    client = RecordingClient(server)
    async with running(client):
        server.reply(f"GET /rooms/{ROOM_ID}/lanes", {"error": "Down"}, status=500)
        await server.emit("LANE_UPDATE", replayed("e1", roomId=str(ROOM_ID)))
        await eventually(lambda: server.acknowledged == ["e1"])
        assert "LANE_UPDATE" in client.names()
        assert client.get_lane(LANE_ID) is not None
    assert "may be outdated" in caplog.text


async def test_malformed_event_does_not_stop_the_bot(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    async with running(client):
        await server.emit("LANE_CREATE", {"roomId": {"no": "id"}})
        await server.emit("THING", {})
        await eventually(lambda: "THING" in client.names())
        server.seed_room(ROOM_ID, [lane_data(LANE_ID, "new")], [])
