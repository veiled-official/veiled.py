from __future__ import annotations

from typing import Any

import pytest

import veiled
from veiled.ext import commands

from .conftest import running
from .support.command_bot import CommandBot
from .support.fake_veiled import (
    MARA,
    MARA_ID,
    ROLE_ID,
    ROOM_ID,
    FakeVeiled,
    member_data,
    snowflake,
    thread_data,
)
from .support.interactions import MARA_USER, InteractionClient, option
from .support.rooms import MEMBERS, MOD_ID, member_intents, seed_members

Ctx = commands.Context[Any]
THREAD_ID = snowflake(60)


@pytest.mark.parametrize("argument", [str(MARA_ID), f"<@{MARA_ID}>", "mara", "@Mara"])
async def test_member_argument(bot: CommandBot, server: FakeVeiled, argument: str) -> None:
    found: list[veiled.Member] = []
    server.reply(MEMBERS, {"members": [member_data(MARA, ROLE_ID, nickname="M")], "nextCursor": None})

    @bot.command()
    async def show(ctx: Ctx, member: veiled.Member) -> None:
        found.append(member)

    await bot.say(f"!show {argument}")
    assert [(type(member), member.nick) for member in found] == [(veiled.Member, "M")]


async def test_unknown_member_thread_and_invite(bot: CommandBot, server: FakeVeiled) -> None:
    server.reply(MEMBERS, {"members": [], "nextCursor": None})

    @bot.command()
    async def show(ctx: Ctx, member: veiled.Member) -> None: ...

    @bot.command()
    async def thread(ctx: Ctx, thread: veiled.Thread) -> None: ...

    @bot.command()
    async def invite(ctx: Ctx, invite: veiled.Invite) -> None: ...

    @bot.command()
    @commands.dm_only()
    async def private(ctx: Ctx) -> None: ...

    for text, error in (
        ("!show nobody", commands.MemberNotFound),
        (f"!show {MARA_ID}", commands.MemberNotFound),
        ("!thread nothing", commands.ThreadNotFound),
        ("!invite abc", commands.BadInviteArgument),
        ("!private", commands.PrivateMessageOnly),
    ):
        await bot.say(text)
        assert isinstance(bot.error(), error)


async def test_thread_and_invite_arguments(bot: CommandBot, server: FakeVeiled) -> None:
    found: list[Any] = []
    server.reply(f"GET /threads/{THREAD_ID}", {"thread": thread_data(THREAD_ID)})
    server.reply("GET /invites/abc", {"invite": {"code": "abc", "roomId": str(ROOM_ID)}})

    @bot.command()
    async def show(ctx: Ctx, thread: veiled.Thread, invite: veiled.Invite) -> None:
        found.extend([thread.id, invite.code])

    await bot.say(f"!show <#{THREAD_ID}> https://veiled.lol/abc")
    assert found == [THREAD_ID, "abc"]


async def test_members_in_slash_commands(server: FakeVeiled) -> None:
    server.reply(MEMBERS, {"members": [member_data(MARA, ROLE_ID, nickname="M")], "nextCursor": None})
    client = InteractionClient(server)
    found: list[Any] = []

    @client.tree.command()
    async def show(interaction: veiled.Interaction[Any], member: veiled.Member) -> None:
        found.extend([interaction.user, member])

    @client.tree.context_menu()
    async def look(interaction: veiled.Interaction[Any], member: veiled.Member) -> None:
        found.append(member)

    async with running(client):
        resolved = {"users": {str(MARA_ID): {**MARA_USER, "bot": False}}}
        await client.use("show", option("member", 6, str(MARA_ID)), resolved=resolved)
        await client.start_interaction(
            2, {"name": "Look", "type": 2, "target_id": str(MARA_ID), "resolved": resolved}
        )
    assert client.failures == []
    assert [type(item) for item in found] == [veiled.Member] * 3
    user, member, target = found
    assert [role.id for role in user.roles] == [ROLE_ID]
    assert (member.nick, target.nick) == ("M", "M")


async def test_a_cached_member_uses_the_interaction(server: FakeVeiled) -> None:
    seed_members(server)
    client = InteractionClient(server, intents=member_intents())
    found: list[Any] = []

    @client.tree.command()
    async def show(interaction: veiled.Interaction[Any]) -> None:
        found.append(interaction.user)

    async with running(client):
        await client.use("show")
        assert found == [client.rooms[0].get_member(MARA_ID)]
        assert [role.id for role in found[0].roles] == [ROLE_ID, MOD_ID]
