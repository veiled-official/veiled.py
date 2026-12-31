from __future__ import annotations

from typing import Any

import pytest

import veiled
from veiled.ext import commands

from .support.command_bot import CommandBot

Ctx = commands.Context[Any]


class Tools(commands.Cog):
    """Useful things."""

    @commands.command()
    async def add(
        self, ctx: Ctx, a: int, b: int = commands.parameter(default=2, description="Second")
    ) -> None:
        """Add numbers.

        More text.
        """

    @commands.group(aliases=["t"])
    async def tag(self, ctx: Ctx) -> None:
        """Tags."""

    @tag.command()
    async def new(self, ctx: Ctx, *, name: str) -> None:
        """Create a tag."""


@pytest.fixture
async def helper(bot: CommandBot) -> CommandBot:
    await bot.add_cog(Tools())

    @bot.command(hidden=True)
    async def secret(ctx: Ctx) -> None:
        pass

    @bot.command()
    @commands.check(lambda ctx: False)
    async def forbidden(ctx: Ctx) -> None:
        pass

    return bot


async def test_bot_help(helper: CommandBot) -> None:
    await helper.say("!help")
    (text,) = helper.sent()
    assert text == (
        "```\n"
        "\u200bNo Category:\n"
        "  help Shows this message\n"
        "\u200bTools:\n"
        "  add  Add numbers.\n"
        "  tag  Tags.\n"
        "\n"
        "Type !help command for more info on a command.\n"
        "You can also type !help category for more info on a category.\n"
        "```"
    )


async def test_command_cog_and_group_help(helper: CommandBot) -> None:
    await helper.say("!help add")
    assert helper.sent()[-1] == (
        "```\n!add <a> [b=2]\n\nAdd numbers.\n\nMore text.\n\n"
        "Arguments:\n  a No description given\n  b Second (default: 2)\n```"
    )
    await helper.say("!help Tools")
    assert "Useful things." in helper.sent()[-1]
    await helper.say("!help tag")
    assert "![tag|t]" in helper.sent()[-1]
    assert "  new Create a tag." in helper.sent()[-1]
    await helper.say("!help tag new")
    assert "!tag new <name>" in helper.sent()[-1]


async def test_unknown_names_notify_nobody(helper: CommandBot) -> None:
    await helper.say("!help @everyone")
    assert helper.sent()[-1] == 'No command called "@\u200beveryone" found.'
    await helper.say("!help tag nope")
    assert helper.sent()[-1] == 'Command "tag" has no subcommand named nope'
    await helper.say("!help add nope")
    assert helper.sent()[-1] == 'Command "add" has no subcommands.'
    assert helper.server.requests[-1].body["allowed_mentions"]["parse"] == []


async def test_minimal_help(helper: CommandBot) -> None:
    helper.help_command = commands.MinimalHelpCommand(command_attrs={"name": "info"})
    assert helper.get_command("help") is None
    await helper.say("!info")
    assert "__**Tools**__\nadd\u2002tag" in helper.sent()[-1]
    assert "`!info [command]`" in helper.sent()[-1]
    await helper.say("!info tag")
    assert "!tag new \N{EN DASH} Create a tag." in helper.sent()[-1]


async def test_custom_help_and_send_help(helper: CommandBot) -> None:
    class Custom(commands.HelpCommand):
        async def send_bot_help(self, mapping: Any, /) -> None:
            await self.get_destination().send(f"{len(mapping)} groups")

        async def send_command_help(self, command: commands.Command, /) -> None:
            await self.get_destination().send(command.qualified_name)

    helper.help_command = Custom()

    @helper.command()
    async def ask(ctx: Ctx) -> None:
        await ctx.send_help()
        await ctx.send_help("add")
        await ctx.send_help(ctx.command)

    await helper.say("!ask")
    assert helper.sent() == ["2 groups", "add", "ask"]
    helper.help_command = None
    await helper.say("!help")
    assert isinstance(helper.error(), commands.CommandNotFound)


async def test_help_as_direct_message_is_refused() -> None:
    with pytest.raises(veiled.UnsupportedFeature):
        commands.DefaultHelpCommand(dm_help=True)


def test_paginator() -> None:
    paginator = commands.Paginator(max_size=20)
    for line in ("aaaa", "bbbb", "cccc"):
        paginator.add_line(line)
    assert paginator.pages == ["```\naaaa\nbbbb\n```", "```\ncccc\n```"]
    assert all(len(page) <= 20 for page in paginator.pages)
    with pytest.raises(RuntimeError, match="Line exceeds"):
        paginator.add_line("x" * 13)
    paginator.clear()
    assert paginator.pages == []


async def test_help_survives_checks_that_cannot_run(helper: CommandBot) -> None:
    @helper.command()
    @commands.is_owner()
    async def shutdown(ctx: Ctx) -> None:
        pass

    await helper.say("!help")
    assert "add" in helper.sent()[-1]
    assert "shutdown" not in helper.sent()[-1]
