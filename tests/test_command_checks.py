from __future__ import annotations

import asyncio
from typing import Any

import pytest

import veiled
from veiled.ext import commands

from .conftest import running
from .support.command_bot import CommandBot
from .support.fake_veiled import LANE_ID, MARA_ID, OWNER_ID, ROOM_ID, USER_ID, FakeVeiled, snowflake

Ctx = commands.Context[Any]
ACCESS = f"GET /rooms/{ROOM_ID}/members/{MARA_ID}/permissions"
OVERWRITES = f"GET /lanes/{LANE_ID}/permission-overwrites"
MODS_ID = snowflake(40)
KICK = veiled.Permissions(kick_members=True).value
BAN = veiled.Permissions(ban_members=True).value


def access(permissions: int, *names: str) -> dict[str, Any]:
    roles = [
        {"id": str(MODS_ID + index), "name": name, "permissions": "0"} for index, name in enumerate(names)
    ]
    return {"success": True, "permissions": str(permissions), "roles": roles}


def overwrite(target_id: int, *, allow: int = 0, deny: int = 0, kind: str = "role") -> dict[str, Any]:
    return {"targetId": str(target_id), "targetType": kind, "allow": str(allow), "deny": str(deny)}


async def test_custom_checks(bot: CommandBot) -> None:
    allowed = False

    async def predicate(ctx: Ctx) -> bool:
        return allowed

    @bot.command()
    @commands.check(predicate)
    async def work(ctx: Ctx) -> None:
        pass

    await bot.say("!work")
    assert type(bot.error()) is commands.CheckFailure
    allowed = True
    await bot.say("!work")
    assert bot.completed == ["work"]

    @bot.check
    def refuse(ctx: Ctx) -> bool:
        return False

    await bot.say("!work")
    assert isinstance(bot.error(), commands.CheckFailure)


async def test_check_any(bot: CommandBot) -> None:
    no = commands.check(lambda ctx: False)
    yes = commands.check(lambda ctx: True)

    @bot.command()
    @commands.check_any(no, yes)
    async def one(ctx: Ctx) -> None:
        pass

    @bot.command()
    @commands.check_any(no, commands.is_nsfw())
    async def none(ctx: Ctx) -> None:
        pass

    await bot.say("!one")
    assert bot.errors == []
    await bot.say("!none")
    error = bot.error()
    assert isinstance(error, commands.CheckAnyFailure)
    assert isinstance(error.errors[0], commands.NSFWLaneRequired)


async def test_owner(server: FakeVeiled, bot: CommandBot) -> None:
    @bot.command()
    @commands.is_owner()
    async def secret(ctx: Ctx) -> None:
        pass

    with pytest.raises(veiled.UnsupportedFeature, match="owner_id"):
        await bot.say("!secret")
    bot.owner_id = OWNER_ID
    await bot.say("!secret")
    assert isinstance(bot.error(), commands.NotOwner)
    bot.owner_ids = {MARA_ID}
    await bot.say("!secret")
    assert bot.completed == ["secret"]


async def test_roles(server: FakeVeiled, bot: CommandBot) -> None:
    @bot.command()
    @commands.has_role("Mods")
    async def name(ctx: Ctx) -> None:
        pass

    @bot.command()
    @commands.has_any_role(5, MODS_ID)
    async def any_role(ctx: Ctx) -> None:
        pass

    server.reply(ACCESS, access(0, "Mods"))
    await bot.say("!name")
    await bot.say("!any_role")
    assert bot.completed == ["name", "any_role"]
    server.reply(ACCESS, access(0))
    await bot.say("!name")
    assert bot.error().missing_role == "Mods"
    await bot.say("!any_role")
    assert bot.error().missing_roles == [5, MODS_ID]


async def test_room_permissions(server: FakeVeiled, bot: CommandBot) -> None:
    @bot.command()
    @commands.has_room_permissions(kick_members=True, ban_members=True)
    async def kick(ctx: Ctx) -> None:
        pass

    server.reply(ACCESS, access(KICK))
    await bot.say("!kick")
    error = bot.error()
    assert error.missing_permissions == ["ban_members"]
    assert str(error) == "You are missing Ban Members permission(s) to run this command."
    server.reply(ACCESS, access(veiled.Permissions(administrator=True).value))
    await bot.say("!kick")
    assert bot.completed == ["kick"]
    with pytest.raises(TypeError, match="Unknown"):
        commands.has_permissions(fly=True)


@pytest.mark.parametrize(
    ("overwrites", "allowed"),
    [
        ([], True),
        ([overwrite(MODS_ID, deny=KICK)], False),
        ([overwrite(snowflake(13), deny=KICK), overwrite(MODS_ID, allow=KICK)], True),
        ([overwrite(MODS_ID, deny=KICK), overwrite(MARA_ID, allow=KICK, kind="member")], True),
        ([overwrite(MODS_ID, allow=KICK), overwrite(MARA_ID, deny=KICK, kind="member")], False),
        ([overwrite(snowflake(99), deny=KICK), overwrite(USER_ID, deny=KICK, kind="member")], True),
        ([overwrite(MODS_ID, deny=KICK), overwrite(MODS_ID + 1, allow=KICK)], True),
    ],
)
async def test_lane_permissions(
    server: FakeVeiled, bot: CommandBot, overwrites: list[dict[str, Any]], allowed: bool
) -> None:
    @bot.command()
    @commands.has_permissions(kick_members=True)
    async def kick(ctx: Ctx) -> None:
        pass

    server.reply(ACCESS, access(KICK, "Mods", "Helpers"))
    server.reply(OVERWRITES, {"success": True, "overwrites": overwrites})
    await bot.say("!kick")
    assert bot.completed == (["kick"] if allowed else [])


async def test_lane_permissions_need_manage_lanes(server: FakeVeiled, bot: CommandBot) -> None:
    ran: list[int] = []

    @bot.command()
    @commands.has_permissions(kick_members=True)
    async def kick(ctx: Ctx) -> None:
        ran.append(1)

    server.reply(ACCESS, access(KICK))
    server.reply(OVERWRITES, {"success": False, "error": "Access denied"}, status=400)
    with pytest.raises(veiled.ClientException, match="manage_lanes"):
        await bot.say("!kick")
    assert ran == []


async def test_cooldown(bot: CommandBot) -> None:
    @bot.command()
    @commands.cooldown(2, 60, commands.BucketType.user)
    async def work(ctx: Ctx, number: int = 1) -> None:
        if number == 0:
            work.reset_cooldown(ctx)

    for _ in range(2):
        await bot.say("!work")
    await bot.say("!work")
    error = bot.error()
    assert isinstance(error, commands.CommandOnCooldown)
    assert 59 < error.retry_after <= 60
    assert error.type is commands.BucketType.user
    other = {"id": str(OWNER_ID), "username": "noor", "displayName": None, "isBot": False}
    await bot.say("!work 0", author=other)
    assert bot.errors == []


def test_cooldown_window() -> None:
    cooldown = commands.Cooldown(2, 10)
    assert cooldown.update_rate_limit(100) is None
    assert cooldown.update_rate_limit(105) is None
    assert cooldown.update_rate_limit(106) == 4
    assert cooldown.get_tokens(106) == 0
    assert cooldown.update_rate_limit(110) is None
    assert cooldown.get_tokens(110) == 1


async def test_dynamic_cooldown(bot: CommandBot) -> None:
    def choose(ctx: Ctx) -> commands.Cooldown | None:
        return None if ctx.author.id == OWNER_ID else commands.Cooldown(1, 60)

    @bot.command()
    @commands.dynamic_cooldown(choose, commands.BucketType.user)
    async def work(ctx: Ctx) -> None:
        pass

    owner = {"id": str(OWNER_ID), "username": "noor", "displayName": None, "isBot": False}
    for _ in range(3):
        await bot.say("!work", author=owner)
    assert bot.errors == []
    await bot.say("!work")
    await bot.say("!work")
    assert isinstance(bot.error(), commands.CommandOnCooldown)


@pytest.mark.parametrize("wait", [True, False])
async def test_max_concurrency(bot: CommandBot, wait: bool) -> None:
    gate = asyncio.Event()
    running_now: list[int] = []

    @bot.command()
    @commands.max_concurrency(1, wait=wait)
    async def slow(ctx: Ctx) -> None:
        running_now.append(1)
        assert len(running_now) == 1
        await gate.wait()
        running_now.pop()

    first = asyncio.create_task(bot.say("!slow"))
    second = asyncio.create_task(bot.say("!slow"))
    await asyncio.sleep(0.02)
    gate.set()
    await asyncio.gather(first, second)
    assert [type(error) for error in bot.errors] == ([] if wait else [commands.MaxConcurrencyReached])
    bot.errors.clear()
    await bot.say("!slow")
    assert bot.errors == []


async def test_max_concurrency_is_free_after_a_bad_argument(bot: CommandBot) -> None:
    @bot.command()
    @commands.max_concurrency(1)
    async def slow(ctx: Ctx, number: int) -> None:
        pass

    for _ in range(2):
        await bot.say("!slow x")
        assert isinstance(bot.error(), commands.BadArgument)


async def test_owner_options(server: FakeVeiled) -> None:
    with pytest.raises(TypeError, match="not both"):
        CommandBot(server, owner_id=1, owner_ids={2})
    bot = CommandBot(server, owner_ids={MARA_ID})
    async with running(bot):
        assert (await bot.message("x")).author.id in bot.owner_ids
