from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest

import veiled

from .conftest import EventLog, eventually, running
from .support.fake_veiled import LANE_ID, MARA_ID, ROOM_ID, FakeVeiled, lane_data, snowflake
from .support.rooms import bodies, text_lane

EVENT_ID = snowflake(95)
VOICE_ID = snowflake(96)
CREATE = f"POST /rooms/{ROOM_ID}/events"
EVENT = f"/events/{EVENT_ID}"
START = datetime(2027, 1, 5, 18, tzinfo=UTC)
NAMES = (
    "scheduled_event_create",
    "scheduled_event_update",
    "scheduled_event_user_add",
    "scheduled_event_user_remove",
)


def event_data(name: str = "Party", **extra: Any) -> dict[str, Any]:
    return {
        "id": str(EVENT_ID),
        "roomId": str(ROOM_ID),
        "laneId": str(VOICE_ID),
        "creatorId": str(MARA_ID),
        "name": name,
        "description": None,
        "locationType": "VOICE",
        "externalLocation": None,
        "scheduledStartAt": "2027-01-05T18:00:00.000Z",
        "scheduledEndAt": None,
        "timezone": "UTC",
        "status": "SCHEDULED",
        "seriesId": None,
        "rsvpCount": 2,
        **extra,
    }


@pytest.fixture
async def client(server: FakeVeiled) -> AsyncIterator[EventLog]:
    lanes = [lane_data(LANE_ID, "general"), lane_data(VOICE_ID, "Voice", "VOICE")]
    server.reply(f"GET /rooms/{ROOM_ID}/lanes", {"lanes": lanes})
    found = EventLog(server, *NAMES)
    async with running(found):
        yield found


async def emit_update(client: EventLog, server: FakeVeiled, change: dict[str, Any]) -> None:
    count = client.names().count("SCHEDULED_EVENT_UPDATE")
    data = {"roomId": str(ROOM_ID), "eventId": str(EVENT_ID), **change}
    await server.emit("SCHEDULED_EVENT_UPDATE", data)
    await eventually(lambda: client.names().count("SCHEDULED_EVENT_UPDATE") > count)


async def test_create_events(client: EventLog, server: FakeVeiled) -> None:
    server.reply(CREATE, {"event": event_data(), "occurrenceCount": 1}, status=201)
    room = client.rooms[0]
    voice = room.voice_lanes[0]
    event = await room.create_scheduled_event(name="Party", lane=voice, start_time=START)
    assert (event.lane, event.start_time, event.user_count) == (voice, START, 2)
    assert (event.entity_type, event.status) == (veiled.EntityType.voice, veiled.EventStatus.scheduled)
    body = {
        "name": "Party",
        "description": None,
        "laneId": str(VOICE_ID),
        "scheduledStartAt": "2027-01-05T18:00:00+00:00",
        "scheduledEndAt": None,
    }
    text = text_lane(client)
    await room.create_scheduled_event(name="Party", lane=text, start_time=START, location="Park")
    outside = {**body, "laneId": str(LANE_ID), "locationType": "EXTERNAL", "externalLocation": "Park"}
    assert bodies(server, CREATE) == [{**body, "locationType": "VOICE"}, outside]
    with pytest.raises(TypeError, match="voice lane"):
        await room.create_scheduled_event(name="Party", lane=text, start_time=START)
    with pytest.raises(ValueError, match="time zone"):
        await room.create_scheduled_event(name="x", lane=voice, start_time=START.replace(tzinfo=None))


async def test_edit_and_cancel_an_event(client: EventLog, server: FakeVeiled) -> None:
    server.reply(f"GET {EVENT}", {"event": event_data()})
    server.reply(f"PATCH {EVENT}", {"event": event_data("Dance")})
    server.reply(f"DELETE {EVENT}", {"success": True})
    room = client.rooms[0]
    event = await room.fetch_scheduled_event(EVENT_ID)
    assert (await event.edit(name="Dance", end_time=None)).name == "Dance"
    await event.edit(location="Park", lane=text_lane(client))
    await event.edit(location=None, lane=room.voice_lanes[0])
    assert bodies(server, f"PATCH {EVENT}") == [
        {"name": "Dance", "scheduledEndAt": None},
        {"laneId": str(LANE_ID), "locationType": "EXTERNAL", "externalLocation": "Park"},
        {"laneId": str(VOICE_ID), "locationType": "VOICE", "externalLocation": None},
    ]
    with pytest.raises(TypeError, match="new lane"):
        await event.edit(location=None)
    with pytest.raises(TypeError, match="at least one"):
        await event.edit()
    await event.cancel()
    server.reply(f"GET {EVENT}", {"event": event_data(roomId="5")})
    with pytest.raises(veiled.NotFound):
        await room.fetch_scheduled_event(EVENT_ID)


async def test_lists_of_events_and_users(client: EventLog, server: FakeVeiled) -> None:
    server.reply(f"GET /rooms/{ROOM_ID}/events", {"events": [event_data()]})
    [event] = await client.rooms[0].fetch_scheduled_events()
    mara = {"id": str(MARA_ID), "username": "mara", "global_name": "Mara", "avatar": None}
    server.reply(f"GET {EVENT}/users", {"users": [{"user": mara}], "count": 1})
    users = [user async for user in event.users()]
    assert [(user.id, user.display_name, user.bot) for user in users] == [(MARA_ID, "Mara", False)]


async def test_events_from_the_gateway(client: EventLog, server: FakeVeiled) -> None:
    mara = {"id": str(MARA_ID), "username": "mara", "displayName": "Mara", "avatar": None, "isBot": False}
    server.reply(f"GET /users/{MARA_ID}", mara)
    old, new = event_data(), event_data("Dance")
    cancelled = event_data("Dance", status="CANCELLED")
    changes: list[dict[str, Any]] = [
        {"action": "CREATED", "before": None, "after": old},
        {"action": "UPDATED", "before": old, "after": new},
        {"action": "UPDATED"},
        {"action": "RSVP_ADDED", "before": None, "after": new, "userId": str(MARA_ID)},
        {"action": "RSVP_REMOVED", "before": new, "after": None, "userId": str(MARA_ID)},
        {"action": "RSVP_UPDATED"},
        {"action": "CANCELLED", "before": new, "after": cancelled},
    ]
    for change in changes:
        await emit_update(client, server, change)
    create, update, add, remove, cancel = NAMES[0], NAMES[1], NAMES[2], NAMES[3], NAMES[1]
    assert client.logged() == [create, update, add, remove, cancel]
    assert [event.name for event in client.log[1][1]] == ["Party", "Dance"]
    assert client.log[2][1][1].id == MARA_ID
    assert client.log[4][1][1].status is veiled.EventStatus.cancelled
