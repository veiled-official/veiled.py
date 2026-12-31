from __future__ import annotations

from typing import Any

import veiled

from .fake_veiled import LANE_ID, MARA, OWNER_ID, ROOM_ID, FakeVeiled, member_data, role_data, snowflake

MOD_ID = snowflake(14)
MEMBERS = f"GET /rooms/{ROOM_ID}/members"
OWNER = {"id": str(OWNER_ID), "username": "leo", "displayName": None, "avatar": None, "isBot": False}


def member_intents() -> veiled.Intents:
    intents = veiled.Intents.default()
    intents.members = True
    intents.presences = True
    return intents


def seed_members(server: FakeVeiled) -> None:
    roles = [role_data(), role_data(MOD_ID, "Mods", position=2, color=0xFF0000, permissions="8192")]
    server.reply(f"GET /rooms/{ROOM_ID}/roles", {"roles": roles})
    rows = [member_data(OWNER), member_data(MARA, MOD_ID, nickname="Mar")]
    server.reply(MEMBERS, {"members": rows, "nextCursor": None})


def bodies(server: FakeVeiled, route: str) -> list[Any]:
    return [seen.body for seen in server.requests if seen.route == route]


def text_lane(client: veiled.Client) -> veiled.TextLane:
    lane = client.get_lane(LANE_ID)
    assert isinstance(lane, veiled.TextLane)
    return lane
