from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

import veiled

from .conftest import EventLog, RecordingClient, eventually, running
from .support.command_bot import SEND
from .support.fake_veiled import (
    CREATED_AT,
    LANE_ID,
    MARA,
    MARA_ID,
    OWNER_ID,
    ROLE_ID,
    ROOM_ID,
    FakeVeiled,
    member_data,
    message_data,
    message_event,
    snowflake,
)
from .support.rooms import MEMBERS, MOD_ID, bodies, member_intents, seed_members, text_lane

EVENTS = ("member_join", "member_remove", "member_update", "member_ban", "member_unban", "presence_update")
NEW_ID = snowflake(4)
NEW = {"id": str(NEW_ID), "username": "noor", "displayName": None, "avatar": None, "isBot": False}
MEMBER = f"/rooms/{ROOM_ID}/members/{MARA_ID}"


@pytest.fixture
async def client(server: FakeVeiled) -> AsyncIterator[EventLog]:
    seed_members(server)
    found = EventLog(server, *EVENTS, intents=member_intents())
    async with running(found):
        yield found


def mara(client: veiled.Client) -> veiled.Member:
    member = client.rooms[0].get_member(MARA_ID)
    assert member is not None
    return member


async def emit(client: EventLog, server: FakeVeiled, name: str, **data: Any) -> None:
    count = client.names().count(name)
    await server.emit(name, {"roomId": str(ROOM_ID), "userId": str(MARA_ID), **data})
    await eventually(lambda: client.names().count(name) > count)


async def test_members_load_with_the_intent(client: EventLog) -> None:
    room, member = client.rooms[0], mara(client)
    assert (member.display_name, member.nick, member.name) == ("Mar", "Mar", "mara")
    assert [role.id for role in member.roles] == [ROLE_ID, MOD_ID]
    assert member.top_role == room.get_role(MOD_ID)
    assert member.color.value == 0xFF0000
    assert member.room_permissions.manage_messages
    assert not member.room_permissions.administrator
    assert member.joined_at == datetime.fromisoformat(CREATED_AT)
    assert room.owner is not None
    assert room.owner.room_permissions == veiled.Permissions.all()
    assert room.member_count == 2
    assert room.get_member_named("Mar") == member
    assert member == client.get_user(MARA_ID)
    mods = room.get_role(MOD_ID)
    assert mods is not None
    assert mods.members == [member]


async def test_members_do_not_load_without_the_intent(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    async with running(client):
        assert client.rooms[0].members == []
        assert client.rooms[0].member_count == 3
        message = await client._state.create_message(text_lane(client), message_data(snowflake(50)))
        assert type(message.author) is veiled.User
    assert MEMBERS not in server.routes()


async def test_pages_of_members(client: EventLog, server: FakeVeiled) -> None:
    server.reply(MEMBERS, {"members": [member_data(NEW)], "nextCursor": None})
    server.reply_once(MEMBERS, {"members": [member_data()], "nextCursor": "next"})
    before = len(server.requests)
    found = [member.id async for member in client.rooms[0].fetch_members(limit=None)]
    assert found == [MARA_ID, NEW_ID]
    assert [seen.query for seen in server.requests[before:]] == [
        {"limit": "500"},
        {"limit": "500", "cursor": "next"},
    ]


async def test_fetch_member_takes_only_the_exact_id(client: EventLog, server: FakeVeiled) -> None:
    assert (await client.rooms[0].fetch_member(MARA_ID)).nick == "Mar"
    assert server.requests[-1].query == {"limit": "500", "search": str(MARA_ID)}
    with pytest.raises(veiled.NotFound):
        await client.rooms[0].fetch_member(NEW_ID)


async def test_messages_have_members(client: EventLog) -> None:
    content = f"hi <@{OWNER_ID}>"
    message = await client._state.create_message(text_lane(client), message_data(snowflake(50), content))
    assert message.author is mara(client)
    assert [type(user) for user in message.mentions] == [veiled.Member]


async def test_join_and_leave(client: EventLog, server: FakeVeiled) -> None:
    server.reply(MEMBERS, {"members": [member_data(NEW)], "nextCursor": None})
    await emit(client, server, "MEMBER_JOIN", userId=str(NEW_ID))
    await eventually(client.logged)
    joined = client.log[0][1][0]
    assert (joined.id, joined.room.member_count) == (NEW_ID, 3)
    await emit(client, server, "MEMBER_JOIN", userId=str(NEW_ID))
    await emit(client, server, "MEMBER_LEAVE", userId=str(NEW_ID))
    await emit(client, server, "MEMBER_LEAVE", userId=str(NEW_ID))
    assert client.logged() == ["member_join", "member_remove"]
    assert client.log[1][1] == (joined,)


async def test_updates_keep_the_member_object(client: EventLog, server: FakeVeiled) -> None:
    member = mara(client)
    nested = {"user": MARA, "nick": "M", "roles": [str(MOD_ID)], "joined_at": CREATED_AT}
    await emit(client, server, "MEMBER_UPDATE", nickname="M", member=nested)
    await emit(client, server, "MEMBER_ROLE_REMOVE", roleId=str(MOD_ID), roleIds=[])
    until = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    await emit(client, server, "MEMBER_TIMEOUT", timeoutUntil=until)
    assert member.is_timed_out()
    await emit(client, server, "MEMBER_TIMEOUT", timeoutUntil=None)
    await emit(client, server, "MEMBER_UPDATE", nickname="M", member={**nested, "roles": []})
    assert client.logged() == ["member_update"] * 4
    before, after = client.log[0][1]
    assert (before.nick, after) == ("Mar", member)
    assert [len(entry[0].roles) for _, entry in client.log] == [2, 2, 1, 1]
    assert (member.nick, member.is_timed_out(), member.roles) == ("M", False, [member.room.default_role])


async def test_ban_removes_the_member(client: EventLog, server: FakeVeiled) -> None:
    member = mara(client)
    await emit(client, server, "MEMBER_BAN")
    await emit(client, server, "MEMBER_UNBAN")
    assert client.logged() == ["member_ban", "member_remove", "member_unban"]
    assert client.log[0][1] == (client.rooms[0], member)
    assert client.rooms[0].get_member(MARA_ID) is None


async def test_presence(client: EventLog, server: FakeVeiled) -> None:
    await emit(client, server, "PRESENCE_UPDATE", status="DND")
    await emit(client, server, "PRESENCE_UPDATE", status="DND")
    assert client.logged() == ["presence_update"]
    assert client.log[0][1][0].status is veiled.Status.offline
    assert mara(client).status is veiled.Status.dnd


async def test_a_reconnect_dispatches_the_differences(client: EventLog, server: FakeVeiled) -> None:
    server.reply(MEMBERS, {"members": [member_data(), member_data(NEW)], "nextCursor": None})
    await server.drop()
    await eventually(lambda: "resumed" in client.names())
    await eventually(lambda: len(client.log) == 3)
    assert client.logged() == ["member_update", "member_join", "member_remove"]
    assert mara(client).nick is None


async def test_edit_member(client: EventLog, server: FakeVeiled) -> None:
    server.reply(f"PATCH {MEMBER}/nickname", {"member": {}})
    server.reply(f"POST /rooms/{ROOM_ID}/timeouts", {"member": {}})
    room, member = client.rooms[0], mara(client)
    changed = await member.edit(nick="", roles=room.roles, reason="cleanup")
    body = {"nickname": None, "roleIds": [str(MOD_ID)], "reason": "cleanup"}
    assert bodies(server, f"PATCH {MEMBER}/nickname") == [body]
    assert (changed.nick, member.nick) == (None, "Mar")
    await member.timeout(timedelta(minutes=5), reason="spam")
    sent = bodies(server, f"POST /rooms/{ROOM_ID}/timeouts")
    assert sent == [{"userId": str(MARA_ID), "duration": 300, "reason": "spam"}]
    server.reply(f"DELETE /rooms/{ROOM_ID}/timeouts/{MARA_ID}", {"member": {}})
    assert (await member.edit(timed_out_until=None)).timed_out_until is None
    with pytest.raises(veiled.UnsupportedFeature):
        await member.timeout(None, reason="no")
    with pytest.raises(TypeError, match="time zone"):
        await member.timeout(datetime.now())
    with pytest.raises(TypeError):
        await member.edit()


async def test_roles_of_a_member(client: EventLog, server: FakeVeiled) -> None:
    role = veiled.Object(MOD_ID)
    server.reply(f"PUT {MEMBER}/roles/{MOD_ID}", {"success": True})
    server.reply(f"DELETE {MEMBER}/roles/{MOD_ID}", {"success": True})
    await mara(client).add_roles(role, reason="helper")
    await mara(client).remove_roles(role)
    assert bodies(server, f"PUT {MEMBER}/roles/{MOD_ID}") == [{"reason": "helper"}]
    assert bodies(server, f"DELETE {MEMBER}/roles/{MOD_ID}") == [{}]


async def test_moderation(client: EventLog, server: FakeVeiled) -> None:
    ban = f"/rooms/{ROOM_ID}/bans/{MARA_ID}"
    server.reply(f"DELETE {MEMBER}", {"success": True})
    server.reply(f"PUT {ban}", {"ban": {}})
    server.reply(f"DELETE {ban}", {"success": True})
    member = mara(client)
    await member.kick(reason="spam")
    await member.ban(delete_message_days=1)
    await member.unban()
    assert bodies(server, f"DELETE {MEMBER}") == [{"reason": "spam"}]
    assert bodies(server, f"PUT {ban}") == [{"deleteMessageDays": 1}]
    with pytest.raises(ValueError, match="0 and 7"):
        await member.ban(delete_message_days=8)


async def test_bans(client: EventLog, server: FakeVeiled) -> None:
    route = f"GET /rooms/{ROOM_ID}/bans"
    row = {"userId": str(NEW_ID), "reason": "spam", "expiresAt": None, "createdAt": CREATED_AT, "user": NEW}
    server.reply(route, {"bans": [row]})
    server.reply_once(route, {"bans": [{**row, "user": None, "userId": str(5000 + n)} for n in range(100)]})
    entries = [entry async for entry in client.rooms[0].bans(limit=None)]
    assert len(entries) == 101
    assert (entries[-1].user.name, entries[-1].reason) == ("noor", "spam")
    assert server.requests[-1].query == {"limit": "100", "before": "5099"}


async def test_reactions_of_members(client: EventLog, server: FakeVeiled) -> None:
    seen: list[Any] = []

    @client.event
    async def on_reaction_add(reaction: veiled.Reaction, user: veiled.User) -> None:
        seen.append(user)

    await server.emit("MESSAGE_CREATE", message_event(snowflake(50)))
    await eventually(lambda: client.cached_messages)
    data = {"messageId": str(snowflake(50)), "laneId": str(LANE_ID), "roomId": str(ROOM_ID)}
    await server.emit("MESSAGE_REACTION_ADD", {**data, "userId": str(MARA_ID), "emoji": "👍"})
    await eventually(lambda: seen)
    assert seen == [mara(client)]
    assert seen[0].nick == "Mar"
    assert SEND not in server.routes()
