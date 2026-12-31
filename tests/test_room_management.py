from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

import veiled

from .conftest import EventLog, running
from .support.fake_veiled import (
    CATEGORY_ID,
    LANE_ID,
    MARA_ID,
    ROLE_ID,
    ROOM_ID,
    FakeVeiled,
    lane_data,
    role_data,
    snowflake,
)
from .support.rooms import MOD_ID, bodies, member_intents, seed_members, text_lane

LANE = f"/lanes/{LANE_ID}"
LANES = f"POST /rooms/{ROOM_ID}/lanes"
NEW_ID = snowflake(20)


@pytest.fixture
async def client(server: FakeVeiled) -> AsyncIterator[EventLog]:
    seed_members(server)
    found = EventLog(server, intents=member_intents())
    async with running(found):
        yield found


async def test_create_and_edit_a_role(client: EventLog, server: FakeVeiled) -> None:
    server.reply(f"POST /rooms/{ROOM_ID}/roles", {"role": role_data(NEW_ID, "Helpers")})
    server.reply(f"PATCH /roles/{NEW_ID}", {"role": role_data(NEW_ID, "Team", unicodeEmoji="⭐")})
    server.reply(f"DELETE /roles/{NEW_ID}", {"success": True})
    server.reply(f"PUT /rooms/{ROOM_ID}/roles/reorder", {"success": True})
    room = client.rooms[0]
    permissions = veiled.Permissions(kick_members=True)
    role = await room.create_role(
        name="Helpers", permissions=permissions, color=veiled.Color.red(), hoist=True, reason="für alle"
    )
    assert bodies(server, f"POST /rooms/{ROOM_ID}/roles") == [
        {"name": "Helpers", "permissions": str(permissions.value), "color": 0xE74C3C, "hoist": True}
    ]
    changed = await role.edit(name="Team", position=3, display_icon="⭐")
    assert bodies(server, f"PATCH /roles/{NEW_ID}") == [{"name": "Team", "unicodeEmoji": "⭐", "position": 3}]
    assert (changed.name, changed.display_icon, role.name) == ("Team", "⭐", "Helpers")
    await room.edit_role_positions({role: 2})
    assert server.requests[-1].body == {"positions": [{"roleId": str(NEW_ID), "position": 2}]}
    await role.delete()
    with pytest.raises(TypeError):
        await role.edit()
    with pytest.raises(TypeError):
        await role.edit(icon=b"")


async def test_the_reason_of_a_role_goes_to_a_header(
    client: EventLog, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []

    async def attempt(*args: Any) -> dict[str, Any]:
        seen.append(args[2])
        return {"role": role_data()}

    monkeypatch.setattr(client._http, "_attempt", attempt)
    role = client.rooms[0].roles[0]
    await role.edit(name="x", reason="für alle")
    await role.edit(name="x")
    assert seen == [{"X-Audit-Log-Reason": "f%C3%BCr%20alle"}, {}]


async def test_create_lanes(client: EventLog, server: FakeVeiled) -> None:
    room = client.rooms[0]
    category = room.categories[0]
    role = room.roles[0]
    server.reply(LANES, {"lane": lane_data(NEW_ID, "new")})
    secret = {role: veiled.PermissionOverwrite(view_lanes=False, send_messages=True)}
    lane = await room.create_text_lane("new", category=category, topic="Hi", overwrites=secret, nsfw=True)
    assert (lane.id, lane.name) == (NEW_ID, "new")
    overwrite = {"targetId": str(ROLE_ID), "targetType": "role", "allow": "2048", "deny": "1024"}
    assert bodies(server, LANES)[0] == {
        "type": "TEXT",
        "name": "new",
        "parentId": str(CATEGORY_ID),
        "topic": "Hi",
        "isNSFW": True,
        "permissionOverwrites": [overwrite],
    }
    server.reply(LANES, {"lane": lane_data(NEW_ID, "new", "VOICE", bitrateKbps=64, userLimit=5)})
    voice = await category.create_voice_lane("new", bitrate=64000, user_limit=5)
    assert (voice.bitrate, voice.user_limit) == (64000, 5)
    assert bodies(server, LANES)[1]["bitrateKbps"] == 64
    server.reply(LANES, {"lane": lane_data(NEW_ID, "new", "MEDIA")})
    forum = await room.create_forum(
        "new",
        media=True,
        available_tags=[
            veiled.ForumTag(name="Bug", emoji="🐛"),
            veiled.ForumTag(name="Done", moderated=True),
        ],
        default_reaction_emoji="<:up:77>",
        default_sort_order=veiled.ForumOrderType.creation_date,
        require_tag=True,
    )
    assert forum.is_media()
    assert bodies(server, LANES)[2] == {
        "type": "MEDIA",
        "name": "new",
        "availableTags": [
            {"name": "Bug", "moderated": False, "emojiName": "🐛"},
            {"name": "Done", "moderated": True},
        ],
        "defaultReactionEmojiId": "77",
        "defaultReactionEmojiName": "up",
        "defaultSortOrder": "CREATION_DATE",
        "requireTags": True,
    }
    with pytest.raises(TypeError, match="bitrate"):
        await room.create_text_lane("new", bitrate=1)
    with pytest.raises(TypeError, match="topic"):
        await room.create_category("new", topic="x")


async def test_edit_clone_and_delete_a_lane(client: EventLog, server: FakeVeiled) -> None:
    lane = text_lane(client)
    server.reply(f"PATCH {LANE}", {"lane": lane_data(LANE_ID, "changed")})
    server.reply(f"POST {LANE}/clone", {"lane": lane_data(NEW_ID, "copy")})
    server.reply(f"DELETE {LANE}", {"success": True})
    role = client.rooms[0].roles[0]
    changed = await lane.edit(name="changed", category=None, slowmode_delay=3, overwrites={}, reason="x")
    assert (changed.name, lane.name) == ("changed", "general")
    assert bodies(server, f"PATCH {LANE}") == [
        {"name": "changed", "parentId": None, "slowmode": 3, "permissionOverwrites": [], "reason": "x"}
    ]
    await lane.edit(overwrites={role: veiled.PermissionOverwrite(connect=True)})
    sent = bodies(server, f"PATCH {LANE}")[1]["permissionOverwrites"]
    assert sent == [{"targetId": str(ROLE_ID), "type": "role", "allow": str(1 << 20), "deny": "0"}]
    assert (await lane.clone(name="copy")).id == NEW_ID
    await lane.delete()
    refused: list[dict[str, Any]] = [{"available_tags": []}, {"user_limit": 1}, {"reason": "x"}, {}]
    for options in refused:
        with pytest.raises(TypeError):
            await lane.edit(**options)


async def test_overwrites(client: EventLog, server: FakeVeiled) -> None:
    lane, room = text_lane(client), client.rooms[0]
    member, mods = room.get_member(MARA_ID), room.get_role(MOD_ID)
    assert member is not None
    assert mods is not None
    rows = [
        {"targetId": str(MOD_ID), "targetType": "role", "allow": "2048", "deny": "0"},
        {"targetId": str(MARA_ID), "targetType": "member", "allow": "0", "deny": "2048"},
        {"targetId": "99", "targetType": "member", "allow": "0", "deny": "0"},
    ]
    server.reply(f"GET {LANE}/permission-overwrites", {"overwrites": rows})
    found = await lane.fetch_overwrites()
    assert found[mods].send_messages is True
    assert found[member].send_messages is False
    assert found[veiled.Object(99)].is_empty()
    for kind, target in (("role", mods), ("member", member)):
        path = f"{LANE}/permission-overwrites/{kind}/{target.id}"
        server.reply(f"PUT {path}", {"overwrite": {}})
        server.reply(f"DELETE {path}", {"success": True})
    await lane.set_permissions(mods, send_messages=True, attach_files=False, connect=None)
    assert server.requests[-1].body == {"allow": "2048", "deny": str(1 << 15)}
    await lane.set_permissions(member, overwrite=None)
    assert server.requests[-1].route == f"DELETE {LANE}/permission-overwrites/member/{MARA_ID}"
    with pytest.raises(TypeError, match="not both"):
        await lane.set_permissions(mods, overwrite=None, connect=True)
    with pytest.raises(TypeError, match="at least one"):
        await lane.set_permissions(mods)
    with pytest.raises(TypeError, match="Role or a User"):
        await lane.set_permissions(veiled.Object(1), connect=True)  # type: ignore[arg-type]


def test_permission_overwrite() -> None:
    overwrite = veiled.PermissionOverwrite(connect=True, speak=False)
    allow, deny = overwrite.pair()
    assert (allow.connect, deny.speak, overwrite.send_messages) == (True, True, None)
    assert veiled.PermissionOverwrite.from_pair(allow, deny) == overwrite
    overwrite.connect = None
    assert dict(overwrite)["connect"] is None
    with pytest.raises(TypeError, match="Unknown"):
        veiled.PermissionOverwrite(view_channel=True)
    with pytest.raises(AttributeError):
        _ = overwrite.view_channel
    with pytest.raises(TypeError, match="True, False or None"):
        overwrite.speak = 1
