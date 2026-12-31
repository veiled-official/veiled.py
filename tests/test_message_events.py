from __future__ import annotations

import asyncio
from typing import Any

import pytest

import veiled

from .conftest import EventLog, eventually, running
from .support.fake_veiled import (
    LANE_ID,
    MARA,
    MARA_ID,
    ROLE_ID,
    ROOM_ID,
    USER_ID,
    FakeVeiled,
    lane_data,
    message_data,
    message_event,
    snowflake,
)

MESSAGE_ID = snowflake(100)
OTHER_ID = snowflake(4)
OTHER = {
    "id": str(OTHER_ID),
    "username": "noor",
    "displayName": None,
    "avatar": "/uploads/n.png",
    "isBot": False,
}


def reaction(emoji: str = "👍", user_id: int = MARA_ID) -> dict[str, Any]:
    return {
        "roomId": str(ROOM_ID),
        "laneId": str(LANE_ID),
        "messageId": str(MESSAGE_ID),
        "userId": str(user_id),
        "emoji": emoji,
    }


def deleted(*ids: int) -> dict[str, Any]:
    if len(ids) == 1:
        return {"laneId": str(LANE_ID), "messageId": str(ids[0])}
    return {"laneId": str(LANE_ID), "messageIds": [str(item) for item in ids], "bulk": True}


async def test_message(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    server.reply(f"GET /users/{OTHER_ID}", OTHER)
    mentions = [
        {"type": "USER", "targetId": str(USER_ID)},
        {"type": "USER", "targetId": str(OTHER_ID)},
        {"type": "ROLE", "targetId": str(ROLE_ID)},
        {"type": "HERE", "targetId": None},
    ]
    content = f"<@{USER_ID}> <@{OTHER_ID}> <@&{ROLE_ID}> @here <#{LANE_ID}>"
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, content, Mention=mentions))
        await eventually(lambda: client.log)
        (message,) = client.log[0][1]
        assert message.content == content
        assert message.author.id == MARA_ID
        assert client.user in message.mentions
        assert [user.name for user in message.mentions] == ["testbot", "noor"]
        assert message.mentions[1].avatar.url == "https://veiled.lol/uploads/n.png"
        assert message.role_mentions == [client.rooms[0].default_role]
        assert message.lane_mentions == [client.get_lane(LANE_ID)]
        assert message.mention_everyone
        assert client.cached_messages == (message,)
        assert client.get_user(MARA_ID) == message.author


async def test_stored_mention_markup_becomes_mention_text(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    server.reply(f"GET /users/{OTHER_ID}", OTHER)
    content = (
        f'<span class="mention mention-user" data-type="user" data-id="{USER_ID}">@Test Bot</span> '
        f'<span data-type="user" data-id="{OTHER_ID}" data-is-bot="true">@N</span> '
        f'<span class="mention mention-role" data-type="role" data-id="{ROLE_ID}">@Mods</span> '
        '<span class="mention mention-everyone" data-type="everyone">@everyone</span> '
        '<span class="mention mention-time" data-type="time" data-timestamp="x">@time 5pm &amp; on</span>'
        " <span>a</span>"
    )
    mentions = [{"type": "USER", "targetId": str(OTHER_ID)}]
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, content, Mention=mentions))
        await eventually(lambda: client.log)
        message = client.log[0][1][0]
        assert (
            message.content
            == f"<@{USER_ID}> <@{OTHER_ID}> <@&{ROLE_ID}> @everyone @time 5pm & on <span>a</span>"
        )
        assert message.raw_mentions == [USER_ID, OTHER_ID]
        assert message.raw_role_mentions == [ROLE_ID]
        assert not message.mention_everyone


async def test_own_message_has_the_bot_as_author(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    async with running(client):
        author = {"id": str(USER_ID), "username": "testbot", "displayName": "Test Bot", "isBot": True}
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, author=author))
        await eventually(lambda: client.log)
        message = client.log[0][1][0]
        assert message.author == client.user
        assert client.user == message.author


async def test_message_without_the_content_intent(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    async with running(client):
        event = message_event(MESSAGE_ID)
        for key in ("content", "embeds", "attachments"):
            del event[key]
        await server.emit("MESSAGE_CREATE", event)
        await eventually(lambda: client.log)
        message = client.log[0][1][0]
        assert (message.content, message.embeds, message.attachments) == ("", [], [])


@pytest.mark.parametrize("author_id", ["55", f"webhook:{MESSAGE_ID}", "announcement:66"])
async def test_webhook_author(server: FakeVeiled, author_id: str) -> None:
    client = EventLog(server, "message")
    async with running(client):
        author = {"id": author_id, "username": "CI", "isBot": True, "isWebhook": True}
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, author=author, webhookId="55"))
        await eventually(lambda: client.log)
        message = client.log[0][1][0]
        assert (message.author.name, message.webhook_id) == ("CI", 55)
        assert client.get_user(message.author.id) is None


async def test_messages_of_a_lane_stay_in_order(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    release = asyncio.Event()
    server.reply(f"GET /users/{OTHER_ID}", OTHER, wait=release)
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, f"<@{OTHER_ID}>"))
        await server.emit("MESSAGE_CREATE", message_event(snowflake(101)))
        await eventually(lambda: f"GET /users/{OTHER_ID}" in server.routes())
        await asyncio.sleep(0.05)
        assert client.log == []
        release.set()
        await eventually(lambda: len(client.log) == 2)
        assert [args[0].id for _, args in client.log] == [MESSAGE_ID, snowflake(101)]


async def test_mention_of_a_user_that_cannot_load(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    server.reply(f"GET /users/{OTHER_ID}", {"error": "Down"}, status=500)
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, f"<@{OTHER_ID}>"))
        await eventually(lambda: client.log)
        message = client.log[0][1][0]
        assert (message.mentions, message.raw_mentions) == ([], [OTHER_ID])


async def test_edit_and_its_second_copy(server: FakeVeiled) -> None:
    client = EventLog(server, "message", "message_edit", "raw_message_edit")
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, "old"))
        edit = message_event(MESSAGE_ID, "new", isEdited=True)
        await server.emit("MESSAGE_UPDATE", edit)
        await server.emit("MESSAGE_UPDATE", edit)
        await eventually(lambda: client.logged().count("raw_message_edit") == 2)
        assert client.logged() == ["message", "raw_message_edit", "message_edit", "raw_message_edit"]
        raw = client.log[1][1][0]
        before, after = client.log[2][1]
        assert (before.content, after.content) == ("old", "new")
        assert before.edited_at is None
        assert after.edited_at is not None
        assert (raw.room_id, raw.lane_id, raw.cached_message.content) == (ROOM_ID, LANE_ID, "old")


async def test_edit_of_an_unknown_message(server: FakeVeiled) -> None:
    client = EventLog(server, "message_edit", "raw_message_edit")
    async with running(client):
        await server.emit(
            "MESSAGE_UPDATE", message_event(MESSAGE_ID, "new", threadId="7", threadName="Thread")
        )
        await eventually(lambda: client.log)
        (raw,) = client.log[0][1]
        assert client.logged() == ["raw_message_edit"]
        assert raw.cached_message is None
        assert raw.message.lane == client.get_lane(LANE_ID)


async def test_delete_and_its_second_copy(server: FakeVeiled) -> None:
    client = EventLog(server, "message", "message_delete", "raw_message_delete", "raw_message_edit")
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID))
        await server.emit("MESSAGE_DELETE", deleted(MESSAGE_ID))
        await server.emit("MESSAGE_DELETE", deleted(MESSAGE_ID))
        await server.emit("MESSAGE_UPDATE", message_event(MESSAGE_ID, "late"))
        await server.emit("MESSAGE_CREATE", message_event(snowflake(101)))
        await eventually(lambda: client.logged().count("message") == 2)
        assert client.logged() == ["message", "raw_message_delete", "message_delete", "message"]
        assert client.log[1][1][0].cached_message.id == MESSAGE_ID


async def test_bulk_delete(server: FakeVeiled) -> None:
    client = EventLog(server, "bulk_message_delete", "raw_bulk_message_delete")
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID))
        await server.emit("MESSAGE_DELETE", deleted(MESSAGE_ID, snowflake(101)))
        await eventually(lambda: len(client.log) == 2)
        assert client.log[0][1][0].message_ids == {MESSAGE_ID, snowflake(101)}
        assert [message.id for message in client.log[1][1][0]] == [MESSAGE_ID]


async def test_reactions(server: FakeVeiled) -> None:
    client = EventLog(server, "message", "reaction_add", "reaction_remove", "raw_reaction_add")
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID))
        await server.emit("MESSAGE_REACTION_ADD", reaction())
        await server.emit("MESSAGE_REACTION_ADD", reaction(user_id=USER_ID))
        await eventually(lambda: client.logged().count("reaction_add") == 2)
        message = client.log[0][1][0]
        found, user = client.log[2][1]
        assert (found.emoji, user.name, found.message) == ("👍", "mara", message)
        assert (message.reactions[0].count, message.reactions[0].me) == (2, True)
        await server.emit("MESSAGE_REACTION_REMOVE", reaction())
        await server.emit("MESSAGE_REACTION_REMOVE", reaction(user_id=USER_ID))
        await eventually(lambda: client.logged().count("reaction_remove") == 2)
        assert message.reactions == []


async def test_reaction_on_an_unknown_message(server: FakeVeiled) -> None:
    client = EventLog(server, "reaction_add", "raw_reaction_add")
    async with running(client):
        await server.emit("MESSAGE_REACTION_ADD", reaction("<a:wave:5>"))
        await eventually(lambda: client.log)
        (raw,) = client.log[0][1]
        assert client.logged() == ["raw_reaction_add"]
        assert raw.emoji == veiled.PartialEmoji(name="wave", id=5, animated=True)
        assert (raw.message_id, raw.user_id, raw.event_type) == (MESSAGE_ID, MARA_ID, "REACTION_ADD")


async def test_reaction_clear(server: FakeVeiled) -> None:
    client = EventLog(server, "reaction_clear", "reaction_clear_emoji", "raw_reaction_clear")
    rows = [{"emoji": emoji, "userId": str(MARA_ID)} for emoji in ("👍", "🎉", "❤️")]
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, reactions=rows))
        await server.emit("MESSAGE_REACTION_REMOVE_EMOJI", reaction("👍"))
        await server.emit("MESSAGE_REACTION_REMOVE_ALL", reaction())
        await eventually(lambda: len(client.log) == 3)
        assert client.logged() == ["reaction_clear_emoji", "raw_reaction_clear", "reaction_clear"]
        assert [str(item) for item in client.log[2][1][1]] == ["🎉", "❤️"]


async def test_reaction_users(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    route = f"GET /messages/{MESSAGE_ID}/reactions/👍"
    server.reply(route, {"reactions": [{"userId": str(MARA_ID), "User": {"id": str(MARA_ID)}}]})
    async with running(client):
        rows = [{"emoji": "👍", "userId": str(MARA_ID)}]
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, reactions=rows))
        await eventually(lambda: client.log)
        found = client.log[0][1][0].reactions[0]
        assert [user.name async for user in found.users()] == ["mara"]
        assert server.requests[-1].query == {"limit": "100"}


async def test_message_in_a_lane_that_is_not_cached_yet(server: FakeVeiled) -> None:
    client = EventLog(server, "lane_create", "lane_delete", "message")
    lane_id = snowflake(40)
    async with running(client):
        lanes = [lane_data(LANE_ID, "general"), lane_data(lane_id, "new")]
        server.reply(f"GET /rooms/{ROOM_ID}/lanes", {"lanes": lanes})
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID, laneId=str(lane_id)))
        await eventually(lambda: "message" in client.logged())
        assert client.log[-1][1][0].lane is client.get_lane(lane_id)
        assert "lane_create" in client.logged()


async def test_message_cache_size(server: FakeVeiled) -> None:
    client = EventLog(server, "message", "message_delete", "raw_message_delete", max_messages=None)
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID))
        await server.emit("MESSAGE_DELETE", deleted(MESSAGE_ID))
        await eventually(lambda: len(client.log) == 2)
        assert client.logged() == ["message", "raw_message_delete"]
        assert client.cached_messages == ()


async def test_reference_and_system_message(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    async with running(client):
        await server.emit("MESSAGE_CREATE", message_event(MESSAGE_ID))
        await server.emit("MESSAGE_CREATE", message_event(snowflake(101), replyToId=str(MESSAGE_ID)))
        await server.emit("MESSAGE_CREATE", message_event(snowflake(102), flags=1 << 21))
        await eventually(lambda: len(client.log) == 3)
        first, reply, notice = (args[0] for _, args in client.log)
        assert (reply.reference.message_id, reply.reference.resolved) == (MESSAGE_ID, first)
        assert [first.is_system(), notice.is_system()] == [False, True]


async def test_fetch_user(server: FakeVeiled) -> None:
    client = EventLog(server)
    server.reply(f"GET /users/{MARA_ID}", MARA)
    async with running(client):
        assert (await client.fetch_user(MARA_ID)).display_name == "Mara"
        with pytest.raises(veiled.NotFound):
            await client.fetch_user(OTHER_ID)


async def test_event_with_a_nested_message(server: FakeVeiled) -> None:
    client = EventLog(server, "message")
    async with running(client):
        payload = {"roomId": str(ROOM_ID), "laneId": str(LANE_ID), "message": message_data(MESSAGE_ID)}
        await server.emit("MESSAGE_CREATE", payload)
        await eventually(lambda: client.log)
        assert client.log[0][1][0].id == MESSAGE_ID
