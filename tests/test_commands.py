from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

import veiled
from veiled.ext import commands

from .conftest import RecordingClient, eventually, running
from .support.command_bot import CommandBot
from .support.fake_veiled import MARA, USER_ID, FakeVeiled, message_event, snowflake

Ctx = commands.Context[Any]


async def test_command_from_the_gateway(server: FakeVeiled) -> None:
    bot = CommandBot(server)
    heard: list[str] = []

    @bot.command(aliases=["p"])
    async def ping(ctx: Ctx, *words: str) -> None:
        await ctx.send(f"pong {' '.join(words)}")

    @bot.listen()
    async def on_message(message: veiled.Message) -> None:
        heard.append(message.content)

    async with running(bot):
        await server.emit("MESSAGE_CREATE", message_event(snowflake(50), "!ping a b"))
        await eventually(lambda: bot.completed)
        assert bot.sent() == ["pong a b"]
        assert heard == ["!ping a b"]
        await bot.say("!p")
        assert bot.sent()[-1] == "pong "


async def test_ignored_messages(bot: CommandBot) -> None:
    @bot.command()
    async def ping(ctx: Ctx) -> None:
        await ctx.send("pong")

    await bot.say("ping")
    await bot.say("! ping")
    await bot.say("!ping", author={**MARA, "isBot": True})
    await bot.say("!ping", webhookId=str(snowflake(9)))
    await bot.say("!ping", flags=1 << 16)
    assert bot.sent() == []
    assert bot.errors == []
    await bot.say("!nope")
    assert isinstance(bot.error(), commands.CommandNotFound)


async def test_mention_prefix_and_other_prefixes(server: FakeVeiled) -> None:
    async def prefixes(bot: Any, message: veiled.Message) -> list[str]:
        return commands.when_mentioned_or("?", "??")(bot, message)

    bot = CommandBot(server, prefixes, strip_after_prefix=True, case_insensitive=True)
    seen: list[Any] = []

    @bot.command()
    async def ping(ctx: Ctx) -> None:
        seen.append((ctx.prefix, ctx.clean_prefix, ctx.invoked_with))

    async with running(bot):
        await bot.say(f"<@{USER_ID}> ping")
        await bot.say("?   PING")
        mention = f'<span class="mention mention-user" data-type="user" data-id="{USER_ID}">@Test Bot</span>'
        await bot.say(f"{mention} ping")
    assert seen == [
        (f"<@{USER_ID}> ", "@Test Bot ", "ping"),
        ("?", "?", "PING"),
        (f"<@{USER_ID}> ", "@Test Bot ", "ping"),
    ]


async def test_wrong_prefix_type(server: FakeVeiled) -> None:
    bot = CommandBot(server, 5)
    async with running(bot):
        with pytest.raises(TypeError, match="command_prefix"):
            await bot.say("!ping")


async def test_groups(bot: CommandBot) -> None:
    calls: list[Any] = []

    @bot.group(invoke_without_command=True)
    async def tag(ctx: Ctx, name: str = "none") -> None:
        calls.append(("tag", name, ctx.subcommand_passed))

    @tag.command(aliases=["new"])
    async def add(ctx: Ctx, name: str) -> None:
        calls.append(("add", name, ctx.invoked_parents, ctx.invoked_with))

    @tag.group()
    async def admin(ctx: Ctx) -> None:
        calls.append(("admin", str(ctx.invoked_subcommand)))

    @admin.command()
    async def wipe(ctx: Ctx) -> None:
        calls.append(("wipe", str(ctx.command)))

    await bot.say("!tag")
    await bot.say("!tag hello")
    await bot.say("!tag new hello")
    await bot.say("!tag admin wipe")
    assert calls == [
        ("tag", "none", None),
        ("tag", "hello", "hello"),
        ("add", "hello", ["tag"], "new"),
        ("admin", "tag admin wipe"),
        ("wipe", "tag admin wipe"),
    ]
    assert bot.errors == []
    assert bot.get_command("tag admin wipe") is wipe
    assert wipe.root_parent is tag
    assert {str(command) for command in bot.walk_commands()} == {
        "help",
        "tag",
        "tag add",
        "tag admin",
        "tag admin wipe",
    }


async def test_error_handlers(bot: CommandBot) -> None:
    handled: list[Any] = []

    @bot.command()
    async def fail(ctx: Ctx) -> None:
        raise ValueError("broken")

    @fail.error
    async def on_fail(ctx: Ctx, error: commands.CommandError) -> None:
        handled.append((ctx.command_failed, error))

    await bot.say("!fail")
    error = bot.error()
    assert isinstance(error, commands.CommandInvokeError)
    assert isinstance(error.original, ValueError)
    assert handled == [(True, error)]
    assert bot.completed == []


async def test_default_error_handler_logs(bot: CommandBot, caplog: pytest.LogCaptureFixture) -> None:
    @bot.command()
    async def quiet(ctx: Ctx) -> None:
        pass

    ctx = await bot.get_context(await bot.message("!quiet"))
    with caplog.at_level(logging.ERROR, "veiled"):
        await commands.Bot.on_command_error(bot, ctx, commands.CommandError("lost"))
        assert "Ignoring exception in command quiet" in caplog.text
        caplog.clear()
        quiet.error(quiet.callback)
        await commands.Bot.on_command_error(bot, ctx, commands.CommandError("lost"))
        assert caplog.text == ""


async def test_missing_intent_is_logged(server: FakeVeiled, caplog: pytest.LogCaptureFixture) -> None:
    bot = commands.Bot("!", intents=veiled.Intents.default(), api_url=server.url)
    with caplog.at_level(logging.WARNING, "veiled"):
        async with running(bot):
            assert "message_content" in caplog.text


async def test_hooks_run_around_the_command(bot: CommandBot) -> None:
    order: list[str] = []

    @bot.before_invoke
    async def before_all(ctx: Ctx) -> None:
        order.append("bot before")

    @bot.after_invoke
    async def after_all(ctx: Ctx) -> None:
        order.append("bot after")

    async def before(ctx: Ctx) -> None:
        order.append("before")

    @bot.command()
    @commands.before_invoke(before)
    async def work(ctx: Ctx, number: int) -> None:
        order.append("work")
        raise RuntimeError

    @work.after_invoke
    async def after(ctx: Ctx) -> None:
        order.append("after")

    await bot.say("!work 1")
    assert order == ["before", "bot before", "work", "after", "bot after"]
    order.clear()
    await bot.say("!work x")
    assert order == []


async def test_registration(bot: CommandBot) -> None:
    @bot.command(aliases=["b"])
    async def a(ctx: Ctx) -> None:
        pass

    with pytest.raises(commands.CommandRegistrationError, match="b is already"):
        bot.command("b")(a.callback)
    with pytest.raises(commands.CommandRegistrationError, match="alias a"):
        bot.command("c", aliases=["a"])(a.callback)
    assert bot.get_command("c") is None
    with pytest.raises(TypeError, match="colour"):
        commands.command(colour=1)(a.callback)
    with pytest.raises(TypeError, match="without spaces"):
        commands.command("two words")(a.callback)
    with pytest.raises(TypeError, match="coroutine"):
        commands.command()(lambda ctx: None)  # type: ignore[arg-type, return-value]
    assert bot.remove_command("b") is a
    assert bot.get_command("a") is a
    assert bot.remove_command("a") is a
    assert bot.get_command("a") is None


async def test_invoke_reinvoke_and_disabled(bot: CommandBot) -> None:
    calls: list[Any] = []

    @bot.command()
    @commands.cooldown(1, 60)
    async def add(ctx: Ctx, number: int) -> None:
        calls.append(number)
        if len(calls) == 1:
            await ctx.reinvoke()

    @bot.command()
    async def both(ctx: Ctx) -> None:
        await ctx.invoke(add, 9)

    await bot.say("!add 4")
    await bot.say("!both")
    assert calls == [4, 4, 9]
    add.update(enabled=False)
    await bot.say("!add 4")
    assert isinstance(bot.error(), commands.DisabledCommand)


async def test_listeners_and_event_names(bot: CommandBot) -> None:
    seen: list[int] = []

    @bot.listen("on_custom")
    async def first(value: int) -> None:
        seen.append(value)

    @bot.listen("on_custom")
    async def second(value: int) -> None:
        seen.append(value * 10)

    bot.dispatch("custom", 1)
    await asyncio.sleep(0)
    bot.remove_listener(first, "on_custom")
    bot.dispatch("custom", 2)
    await asyncio.sleep(0)
    assert seen == [1, 10, 20]
    with pytest.raises(veiled.UnsupportedFeature):
        bot.add_listener(first, "on_poll_vote_add")
    with pytest.raises(veiled.ClientException, match="on_"):
        bot.add_listener(first)


async def test_a_client_without_commands_refuses_command_events(server: FakeVeiled) -> None:
    async def on_command_error(ctx: Any, error: Any) -> None:
        pass

    with pytest.raises(veiled.UnsupportedFeature):
        RecordingClient(server).event(on_command_error)


def test_missing_names_explain_themselves() -> None:
    with pytest.raises(AttributeError, match="room_only"):
        commands.guild_only  # noqa: B018
    with pytest.raises(AttributeError, match="does not support"):
        commands.EmojiConverter  # noqa: B018


async def test_a_command_can_wait_for_the_next_message(server: FakeVeiled) -> None:
    bot = CommandBot(server)

    @bot.command()
    async def ask(ctx: Ctx) -> None:
        answer = await bot.wait_for("message", check=lambda message: message.author == ctx.author, timeout=3)
        await ctx.send(f"you said {answer.content}")

    async with running(bot):
        await server.emit("MESSAGE_CREATE", message_event(snowflake(50), "!ask"))
        await eventually(lambda: bot._events._waiters.get("message"))
        await server.emit("MESSAGE_CREATE", message_event(snowflake(51), "blue"))
        await eventually(bot.sent)
        assert bot.sent() == ["you said blue"]
