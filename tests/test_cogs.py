from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

import veiled
from veiled.ext import commands

from .conftest import eventually, running
from .support.command_bot import CommandBot
from .support.fake_veiled import FakeVeiled

Ctx = commands.Context[Any]


class Music(commands.Cog, command_attrs={"hidden": True}):
    """Plays songs."""

    def __init__(self) -> None:
        self.log: list[Any] = []

    async def cog_load(self) -> None:
        self.log.append("load")

    async def cog_unload(self) -> None:
        self.log.append("unload")

    def cog_check(self, ctx: Ctx) -> bool:
        return ctx.message.content != "!play forbidden"

    async def cog_command_error(self, ctx: Ctx, error: commands.CommandError) -> None:
        self.log.append(type(error).__name__)

    async def cog_before_invoke(self, ctx: Ctx) -> None:
        self.log.append("before")

    @commands.command(aliases=["p"])
    async def play(self, ctx: Ctx, *, song: str) -> None:
        """Play a song."""
        self.log.append(("play", song, ctx.cog is self))

    @play.error
    async def play_error(self, ctx: Ctx, error: commands.CommandError) -> None:
        self.log.append("play_error")

    @commands.group(hidden=False, invoke_without_command=True)
    async def queue(self, ctx: Ctx) -> None:
        self.log.append("queue")

    @queue.command()
    async def clear(self, ctx: Ctx) -> None:
        self.log.append("clear")

    @commands.Cog.listener("on_custom")
    async def hear(self, value: int) -> None:
        self.log.append(value)


async def test_cog(bot: CommandBot) -> None:
    cog = Music()
    await bot.add_cog(cog)
    await bot.say("!play a song")
    await bot.say("!queue clear")
    bot.dispatch("custom", 5)
    await eventually(lambda: 5 in cog.log)
    await bot.say("!play")
    await bot.say("!play forbidden")
    assert cog.log[:6] == ["load", "before", ("play", "a song", True), "before", "clear", 5]
    assert cog.log[6:] == ["play_error", "MissingRequiredArgument", "play_error", "CheckFailure"]
    assert (cog.play.hidden, cog.queue.hidden, cog.clear.hidden) == (True, False, True)
    assert cog.clear.parent is cog.queue
    assert cog.play is not Music.play
    assert cog.description == "Plays songs."
    assert bot.get_cog("Music") is cog
    with pytest.raises(veiled.ClientException, match="already"):
        await bot.add_cog(Music())
    assert await bot.remove_cog("Music") is cog
    assert cog.log[-1] == "unload"
    assert bot.get_command("play") is None
    bot.dispatch("custom", 6)
    await bot.say("!queue")
    assert cog.log[-1] == "unload"


async def test_two_instances_share_nothing(server: FakeVeiled) -> None:
    first, second = Music(), Music()
    first.play.update(enabled=False)
    assert second.play.enabled
    first.play.add_check(lambda ctx: False)
    assert second.play.checks == []


async def test_failed_cog_leaves_nothing(bot: CommandBot) -> None:
    @bot.command()
    async def queue(ctx: Ctx) -> None:
        pass

    with pytest.raises(commands.CommandRegistrationError):
        await bot.add_cog(Music())
    assert bot.get_command("play") is None
    assert bot.get_command("queue") is queue
    assert bot.cogs == {}


async def test_bot_checks_of_a_cog(bot: CommandBot) -> None:
    class Guard(commands.Cog, name="The Guard"):
        async def bot_check(self, ctx: Ctx) -> bool:
            return False

    @bot.command()
    async def ping(ctx: Ctx) -> None:
        pass

    await bot.add_cog(Guard())
    await bot.say("!ping")
    assert isinstance(bot.error(), commands.CheckFailure)
    await bot.remove_cog("The Guard")
    await bot.say("!ping")
    assert bot.errors == []


def test_reserved_and_wrong_names() -> None:
    with pytest.raises(TypeError, match="cog_"):

        class Wrong(commands.Cog):
            @commands.command()
            async def cog_thing(self, ctx: Ctx) -> None:
                pass


EXTENSION = """
from veiled.ext import commands

class Greeter(commands.Cog):
    @commands.command()
    async def greet(self, ctx):
        await ctx.send({text!r})

@commands.command()
async def loose(ctx):
    pass

async def setup(bot):
    await bot.add_cog(Greeter())
    bot.add_command(loose)

async def teardown(bot):
    bot.torn_down = True
"""


def write(path: Path, text: str) -> None:
    path.write_text(text)


@pytest.fixture
def extension(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    path = tmp_path / "greeter_extension.py"
    path.write_text(EXTENSION.format(text="hello"))
    return path


async def test_extension(bot: CommandBot, extension: Path) -> None:
    name = extension.stem
    await bot.load_extension(name)
    await bot.say("!greet")
    with pytest.raises(commands.ExtensionAlreadyLoaded):
        await bot.load_extension(name)
    write(extension, EXTENSION.format(text="hello again"))
    await bot.reload_extension(name)
    await bot.say("!greet")
    assert bot.sent() == ["hello", "hello again"]

    write(extension, "raise ValueError('typo')")
    with pytest.raises(commands.ExtensionFailed, match="typo"):
        await bot.reload_extension(name)
    await bot.say("!greet")
    assert bot.sent()[-1] == "hello again"

    await bot.unload_extension(name)
    assert bot.torn_down  # type: ignore[attr-defined]
    assert bot.get_command("greet") is None
    assert bot.get_command("loose") is None
    assert name not in sys.modules
    with pytest.raises(commands.ExtensionNotLoaded):
        await bot.unload_extension(name)


async def test_broken_extensions(bot: CommandBot, extension: Path) -> None:
    with pytest.raises(commands.ExtensionNotFound):
        await bot.load_extension("no_such_extension_here")
    write(extension, "def setup(bot): pass")
    with pytest.raises(commands.NoEntryPointError):
        await bot.load_extension(extension.stem)
    write(extension, EXTENSION.format(text="x").replace("bot.add_command(loose)", "1 / 0"))
    with pytest.raises(commands.ExtensionFailed):
        await bot.load_extension(extension.stem)
    assert bot.cogs == {}


async def test_close_unloads_cogs(server: FakeVeiled) -> None:
    bot = CommandBot(server)
    cog = Music()
    async with running(bot):
        await bot.add_cog(cog)
    assert cog.log == ["load", "unload"]
