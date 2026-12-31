from __future__ import annotations

from typing import Any

import pytest

import veiled

from .conftest import RecordingClient, eventually, running
from .support.fake_veiled import (
    CATEGORY_ID,
    LANE_ID,
    ROLE_ID,
    ROOM_ID,
    FakeVeiled,
    lane_data,
    role_data,
    room_data,
    snowflake,
)

ROOM_EVENT = {"roomId": str(ROOM_ID)}


class StateClient(RecordingClient):
    def __init__(self, server: FakeVeiled) -> None:
        super().__init__(server)
        self.changes: list[tuple[str, tuple[Any, ...]]] = []
        for name in (
            "room_join room_update room_remove lane_create lane_update lane_delete"
            " role_create role_update role_delete"
        ).split():
            setattr(self, f"on_{name}", self._recorder(name))

    def _recorder(self, name: str) -> Any:
        async def record(*args: Any) -> None:
            self.changes.append((name, args))

        return record


async def test_room_join_update_and_remove(server: FakeVeiled) -> None:
    client = StateClient(server)
    async with running(client):
        second = snowflake(20)
        server.reply(
            "GET /bots/@me/rooms", {"rooms": [room_data(name="Renamed"), room_data(second, "Second")]}
        )
        server.seed_room(second, [lane_data(snowflake(21), "talk")], [])
        await server.emit("BOT_ROOM_ADD", {"roomId": str(second)})
        await eventually(lambda: len(client.changes) == 1)
        name, (room,) = client.changes[0]
        assert (name, room.name, [lane.name for lane in room.lanes]) == ("room_join", "Second", ["talk"])

        await server.emit("ROOM_UPDATE", ROOM_EVENT)
        await eventually(lambda: len(client.changes) == 2)
        name, (before, after) = client.changes[1]
        assert (name, before.name, after.name) == ("room_update", "First", "Renamed")
        assert client.get_room(ROOM_ID) is after

        await server.emit("BOT_ROOM_REMOVE", ROOM_EVENT)
        await eventually(lambda: len(client.changes) == 3)
        assert client.changes[2] == ("room_remove", (after,))
        assert client.rooms == [room]


async def test_lane_create_update_and_delete(server: FakeVeiled) -> None:
    client = StateClient(server)
    async with running(client):
        original = client.get_lane(LANE_ID)
        server.seed_room(
            ROOM_ID,
            [lane_data(LANE_ID, "renamed"), lane_data(snowflake(22), "media", "MEDIA")],
            [role_data()],
        )
        await server.emit("LANE_CREATE", ROOM_EVENT)
        await eventually(lambda: len(client.changes) == 3)
        changes = dict(client.changes)
        before, after = changes["lane_update"]
        assert (before.name, after.name) == ("general", "renamed")
        assert after is original
        assert changes["lane_delete"][0].id == CATEGORY_ID
        (media,) = changes["lane_create"]
        assert isinstance(media, veiled.ForumLane)
        assert media.is_media()


async def test_role_create_update_and_delete(server: FakeVeiled) -> None:
    client = StateClient(server)
    async with running(client):
        roles = f"GET /rooms/{ROOM_ID}/roles"
        moderator = role_data(snowflake(30), "Moderator", position=2)
        server.reply(roles, {"roles": [role_data(permissions="3072"), moderator]})
        await server.emit("ROLE_CREATE", ROOM_EVENT)
        await eventually(lambda: len(client.changes) == 2)
        changes = dict(client.changes)
        assert changes["role_create"][0].name == "Moderator"
        before, after = changes["role_update"]
        assert not before.permissions.send_messages
        assert after.permissions.send_messages
        server.reply(roles, {"roles": [role_data(permissions="3072")]})
        await server.emit("ROLE_DELETE", ROOM_EVENT)
        await eventually(lambda: len(client.changes) == 3)
        assert client.changes[2][0] == "role_delete"
        assert [role.id for role in client.rooms[0].roles] == [ROLE_ID]


async def test_event_without_a_change_dispatches_nothing(server: FakeVeiled) -> None:
    client = StateClient(server)
    async with running(client):
        await server.emit("LANE_UPDATE", ROOM_EVENT)
        await eventually(lambda: "LANE_UPDATE" in client.names())
        assert client.changes == []


async def test_unknown_lane_type_is_a_plain_lane(server: FakeVeiled) -> None:
    server.seed_room(ROOM_ID, [lane_data(LANE_ID, "new", "HOLOGRAM")], [])
    client = RecordingClient(server)
    async with running(client):
        lane = client.get_lane(LANE_ID)
        assert type(lane) is veiled.Lane
        assert lane.type is veiled.LaneType.unknown


async def test_unreadable_room_data_raises(server: FakeVeiled) -> None:
    server.reply("GET /bots/@me/rooms", {"rooms": [{"id": "not-a-number"}]})
    with pytest.raises(veiled.InvalidData):
        async with running(RecordingClient(server)):
            pass
