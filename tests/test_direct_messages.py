from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

import veiled
from veiled.ext import commands

from .conftest import EventLog, eventually, running
from .support.command_bot import message_intents
from .support.fake_veiled import CREATED_AT, MARA, MARA_ID, USER_ID, FakeVeiled, snowflake
from .support.interactions import CLICK_ID, REPLY_ID, InteractionClient
from .support.rooms import bodies

DM_ID = snowflake(200)
MESSAGE_ID = snowflake(201)
DM = f"/dms/{DM_ID}"
MESSAGE = f"/dms/messages/{MESSAGE_ID}"
CALLBACK = f"POST /dms/interactions/{CLICK_ID}/callback"
EVENTS = ("message", "reaction_add", "raw_reaction_remove")
BOT = {"id": str(USER_ID), "username": "testbot", "displayName": "Test Bot", "avatar": None, "isBot": True}


def dm_data(content: str = "hi", *, id: int = MESSAGE_ID, author: Any = MARA, **extra: Any) -> dict[str, Any]:
    return {
        "id": str(id),
        "channelId": str(DM_ID),
        "authorId": str(MARA_ID),
        "content": content,
        "flags": 0,
        "isEdited": False,
        "isPinned": False,
        "updatedAt": CREATED_AT,
        "author": author,
        "embeds": [],
        "attachments": [],
        "reactions": [],
        "mentions": [],
        **extra,
    }


@pytest.fixture
async def client(server: FakeVeiled) -> AsyncIterator[EventLog]:
    server.reply("POST /dms", {"channel": {"id": str(DM_ID)}})
    server.reply(f"POST {DM}/messages", {"message": dm_data(author=BOT)})
    server.reply(f"GET /users/{MARA_ID}", MARA)
    found = EventLog(server, *EVENTS, allowed_mentions=veiled.AllowedMentions.none())
    async with running(found):
        yield found


@pytest.fixture
async def lane(client: EventLog) -> veiled.DMLane:
    return await (await client.fetch_user(MARA_ID)).create_dm()


async def test_send_to_a_user(client: EventLog, server: FakeVeiled, caplog: pytest.LogCaptureFixture) -> None:
    user = await client.fetch_user(MARA_ID)
    assert user.dm_lane is None
    message = await user.send("hi")
    await user.send("again")
    assert bodies(server, "POST /dms") == [{"recipientIds": [str(MARA_ID)]}]
    assert bodies(server, f"POST {DM}/messages") == [{"content": "hi"}, {"content": "again"}]
    assert isinstance(message.lane, veiled.DMLane)
    assert (message.lane.recipient, message.room, message.author) == (user, None, client.user)
    assert caplog.text.count("no allowed_mentions") == 1
    with pytest.raises(veiled.UnsupportedFeature, match="allowed_mentions"):
        await user.send("hi", allowed_mentions=veiled.AllowedMentions.none())


async def test_edit_a_message_without_an_author(
    client: EventLog, server: FakeVeiled, lane: veiled.DMLane
) -> None:
    data = dm_data("new", authorId=str(USER_ID), isEdited=True)
    del data["author"]
    server.reply(f"PATCH {MESSAGE}", {"message": data})
    server.reply(f"DELETE {MESSAGE}", {"success": True})
    message = lane.get_partial_message(MESSAGE_ID)
    edited = await message.edit(content="new")
    assert (edited.content, edited.author) == ("new", client.user)
    await message.delete()


async def test_history_and_pins(client: EventLog, server: FakeVeiled, lane: veiled.DMLane) -> None:
    history = f"GET {DM}/messages"
    server.reply(history, {"messages": [dm_data(id=3)], "hasMore": False, "nextAfter": "3"})
    server.reply_once(history, {"messages": [dm_data(id=2)], "hasMore": True, "nextAfter": "2"})
    after = [message.id async for message in lane.history(after=veiled.Object(1))]
    assert after == [2, 3]
    gone = dm_data(id=4, author=None, authorId=None)
    server.reply(history, {"messages": [gone], "hasMore": False})
    [message] = [item async for item in lane.history(limit=5)]
    assert message.author.name == "Deleted User"
    server.reply(history, {"messages": [dm_data()]})
    assert (await lane.fetch_message(MESSAGE_ID)).author.id == MARA_ID
    server.reply(f"GET {DM}/pins", {"messages": [dm_data(pinnedAt=CREATED_AT)], "hasMore": False})
    assert [item.id async for item in lane.pins()] == [MESSAGE_ID]


async def test_reactions(client: EventLog, server: FakeVeiled, lane: veiled.DMLane) -> None:
    server.reply(f"POST {MESSAGE}/reactions", {"reaction": {}})
    server.reply(f"DELETE {MESSAGE}/reactions/👍", {"success": True})
    rows = [{"userId": str(MARA_ID), "emoji": "👍"}, {"userId": str(USER_ID), "emoji": "👎"}]
    server.reply(f"GET {MESSAGE}/reactions", {"reactions": rows})
    message = await client._state.create_message(lane, dm_data(reactions=rows))
    assert client.user is not None
    await message.add_reaction("👍")
    await message.remove_reaction("👍", client.user)
    assert [user.id async for user in message.reactions[0].users()] == [MARA_ID]
    for action in (
        message.remove_reaction("👍", veiled.Object(MARA_ID)),
        message.clear_reaction("👍"),
        message.clear_reactions(),
        lane.delete_messages([message]),
        lane.purge(),
        message.create_thread(name="x"),
    ):
        with pytest.raises(veiled.UnsupportedFeature, match="direct message"):
            await action
    with pytest.raises(veiled.UnsupportedFeature, match="direct message"):
        lane.typing()


async def test_events(client: EventLog, server: FakeVeiled) -> None:
    await server.emit("DM_MESSAGE_CREATE", {"channelId": str(DM_ID), "message": dm_data()})
    await eventually(lambda: client.logged() == ["message"])
    message = client.log[0][1][0]
    assert (message.lane.id, message.lane.recipient.id, message.content) == (DM_ID, MARA_ID, "hi")
    reaction = {"channelId": str(DM_ID), "messageId": str(MESSAGE_ID), "userId": str(MARA_ID), "emoji": "👍"}
    await server.emit("DM_MESSAGE_REACTION_ADD", reaction)
    await eventually(lambda: len(client.log) == 2)
    assert client.log[1][1][0].message is message
    copy = {**reaction, "laneId": str(DM_ID), "isDM": True}
    await server.emit("MESSAGE_REACTION_REMOVE", copy)
    await eventually(lambda: len(client.log) == 3)
    assert client.log[2][1][0].room_id is None


async def test_commands_in_a_direct_message(server: FakeVeiled) -> None:
    bot = commands.Bot("!", intents=message_intents(), api_url=server.url)
    server.reply(f"POST {DM}/messages", {"message": dm_data(author=BOT)})
    failures: list[Exception] = []

    @bot.command()
    async def ping(ctx: commands.Context[Any]) -> None:
        message = await ctx.send("pong")
        assert message.lane is ctx.lane

    @bot.command()
    @commands.dm_only()
    async def secret(ctx: commands.Context[Any]) -> None:
        await ctx.reply("shh")

    @bot.event
    async def on_command_error(ctx: commands.Context[Any], error: Exception) -> None:
        failures.append(error)

    async with running(bot):
        await server.emit("DM_MESSAGE_CREATE", {"channelId": str(DM_ID), "message": dm_data("!ping")})
        await eventually(lambda: bodies(server, f"POST {DM}/messages"))
        other = dm_data("!secret", id=5)
        await server.emit("DM_MESSAGE_CREATE", {"channelId": str(DM_ID), "message": other})
        await eventually(lambda: len(bodies(server, f"POST {DM}/messages")) == 2)
    assert bodies(server, f"POST {DM}/messages") == [
        {"content": "pong"},
        {"content": "shh", "replyToId": "5"},
    ]
    assert failures == []


async def click(server: FakeVeiled, action: Any, **message: Any) -> InteractionClient:
    client = InteractionClient(server)
    server.reply(CALLBACK, {"acknowledged": True, "message": dm_data("ok", id=REPLY_ID, author=BOT)})
    errors: list[Exception] = []

    class Panel(veiled.ui.View):
        @veiled.ui.button(label="Go", custom_id="go")
        async def go(self, interaction: veiled.Interaction[Any], button: Any) -> None:
            await action(interaction)

        async def on_error(self, interaction: Any, error: Exception, item: Any, /) -> None:
            errors.append(error)

    async with running(client):
        client.add_view(Panel(timeout=None))
        await client.start_interaction(
            3,
            {"component_type": 2, "custom_id": "go", "values": []},
            message={"id": str(MESSAGE_ID), "flags": 0, **message},
            callback_route="dm_component",
            channel_id=str(DM_ID),
            guild_id=None,
            member=None,
        )
    if errors:
        raise errors[0]
    return client


async def test_buttons_in_a_direct_message(server: FakeVeiled) -> None:
    server.reply(f"POST /dms/interactions/{CLICK_ID}/followups", {"interactionId": "next"})

    async def action(interaction: veiled.Interaction[Any]) -> None:
        assert isinstance(interaction.lane, veiled.DMLane)
        assert (interaction.room, interaction.lane.recipient) == (None, interaction.user)
        await interaction.response.send_message("ok")
        private = await interaction.followup.send("more", ephemeral=True)
        assert private.id == "next"
        await interaction.followup.send("public")

    with pytest.raises(veiled.UnsupportedFeature, match="ephemeral=True"):
        await click(server, action)
    assert bodies(server, CALLBACK) == [{"type": "reply", "content": "ok", "ephemeral": False}]


async def test_a_private_message_keeps_its_id(server: FakeVeiled) -> None:
    server.reply("PATCH /dms/interactions/abc/response", {"messageId": "dm-private-abc"})

    async def action(interaction: veiled.Interaction[Any]) -> None:
        assert isinstance(interaction.message, veiled.EphemeralMessage)
        assert interaction.message.id == "abc"
        await interaction.message.edit(content="new")

    await click(server, action, id="dm-private-abc", content="old")
    assert bodies(server, "PATCH /dms/interactions/abc/response") == [{"content": "new"}]
