from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import pytest

import veiled
from veiled import app_commands
from veiled.ext import commands

from .conftest import eventually, running
from .support.command_bot import CommandBot
from .support.fake_veiled import MARA_ID, ROOM_ID, FakeVeiled, message_data
from .support.interactions import (
    COMMAND_CALLBACK,
    MARA_USER,
    REPLY_ID,
    interaction_payload,
    option,
)

Ctx = commands.Context[Any]
Inter = veiled.Interaction[Any]


async def use(bot: CommandBot, name: str, *options: dict[str, Any], kind: int = 2, **data: Any) -> None:
    done: list[str] = []

    async def on_socket_event(event: str, payload: Any) -> None:
        done.append(event)

    bot.event(on_socket_event)
    body = {"id": "1", "name": name, "type": 1, "options": list(options), **data}
    await bot.server.emit("INTERACTION_CREATE", interaction_payload(kind, body))
    await eventually(lambda: done and not bot._interactions._tasks)


@pytest.fixture
def slash_server(server: FakeVeiled) -> FakeVeiled:
    server.reply(COMMAND_CALLBACK, {"acknowledged": True, "message": message_data(REPLY_ID)})
    return server


def answers(bot: CommandBot) -> list[Any]:
    return [seen.body for seen in bot.server.requests if seen.route == COMMAND_CALLBACK]


async def test_one_command_for_messages_and_slash(slash_server: FakeVeiled) -> None:
    bot = CommandBot(slash_server)
    seen: list[Any] = []

    @bot.hybrid_command(description="Greets")
    @app_commands.describe(times="How often")
    async def greet(
        ctx: Ctx,
        user: veiled.User,
        times: commands.Range[int, 1, 3] = 1,
        mode: Literal["a", "b"] = "a",
        *,
        color: veiled.Color | None = None,
    ) -> None:
        seen.append((user.id, times, mode, color, ctx.interaction is not None, ctx.prefix))
        await ctx.send("hello", ephemeral=True)

    slash = bot.tree.get_command("greet")
    assert isinstance(slash, app_commands.Command)
    body = slash.to_dict()
    assert [(item["name"], item["type"]) for item in body["options"]] == [
        ("user", 6),
        ("times", 4),
        ("mode", 3),
        ("color", 3),
    ]
    assert body["options"][1]["description"] == "How often"
    assert body["options"][1]["max_value"] == 3
    async with running(bot):
        await use(
            bot,
            "greet",
            option("user", 6, str(MARA_ID)),
            option("color", 3, "red"),
            resolved={"users": {str(MARA_ID): {**MARA_USER, "bot": False}}},
        )
        await bot.say(f"!greet {MARA_ID} 2 b red")
        red = veiled.Color.red()
        assert seen == [(MARA_ID, 1, "a", red, True, "/"), (MARA_ID, 2, "b", red, False, "!")]
        assert answers(bot) == [{"type": "reply", "content": "hello", "ephemeral": True}]
        assert bot.sent() == ["hello"]
        assert bot.completed == ["greet", "greet"]


async def test_a_wrong_option_reaches_on_command_error(slash_server: FakeVeiled) -> None:
    bot = CommandBot(slash_server)

    @bot.hybrid_command()
    @commands.has_role("admin")
    async def guarded(ctx: Ctx) -> None:
        raise AssertionError

    @bot.hybrid_command()
    async def paint(ctx: Ctx, color: veiled.Color) -> None:
        raise AssertionError

    @bot.hybrid_command()
    @app_commands.check(lambda interaction: False)
    async def never(ctx: Ctx) -> None:
        raise AssertionError

    async with running(bot):
        await use(bot, "paint", option("color", 3, "nothing"))
        assert isinstance(bot.error(), commands.BadColorArgument)
        slash_server.reply(
            f"GET /rooms/{ROOM_ID}/members/{MARA_ID}/permissions", {"permissions": "0", "roles": []}
        )
        await use(bot, "guarded")
        assert isinstance(bot.error(), commands.MissingRole)
        await use(bot, "never")
        assert isinstance(bot.error(), commands.HybridCommandError)


async def test_answers_after_a_deferral(slash_server: FakeVeiled) -> None:
    bot = CommandBot(slash_server)

    @bot.hybrid_command()
    async def slow(ctx: Ctx) -> None:
        async with ctx.typing():
            await ctx.send("done")
        with pytest.raises(veiled.UnsupportedFeature, match="allowed_mentions"):
            await ctx.send("x", allowed_mentions=veiled.AllowedMentions.none())

    async with running(bot):
        await use(bot, "slow")
        assert bot.errors == []
        assert [body["type"] for body in answers(bot)] == ["defer", "reply"]


class Tags(commands.Cog):
    def __init__(self) -> None:
        self.log: list[Any] = []

    def interaction_check(self, interaction: Inter, /) -> bool:
        self.log.append("check")
        return True

    async def cog_app_command_error(self, interaction: Inter, error: app_commands.AppCommandError) -> None:
        self.log.append(type(error).__name__)

    @app_commands.command()
    async def plain(self, interaction: Inter, fail: bool = False) -> None:
        if fail:
            raise RuntimeError
        self.log.append("plain")

    @commands.hybrid_group(fallback="show")
    async def tag(self, ctx: Ctx, name: str = "all") -> None:
        self.log.append(("show", name))

    @tag.command()  # type: ignore[untyped-decorator]
    async def add(self, ctx: Ctx, name: str) -> None:
        self.log.append(("add", name, ctx.cog is self))

    @add.autocomplete("name")  # type: ignore[untyped-decorator]
    async def suggest(self, interaction: Inter, current: str) -> list[app_commands.Choice[str]]:
        self.log.append(("suggest", current))
        return []


async def test_cogs_bring_slash_commands(slash_server: FakeVeiled) -> None:
    bot = CommandBot(slash_server)
    cog = Tags()
    await bot.add_cog(cog)
    assert [command.name for command in cog.get_app_commands()] == ["plain"]
    group = bot.tree.get_command("tag")
    assert isinstance(group, app_commands.Group)
    assert [command.name for command in group.commands] == ["show", "add"]
    async with running(bot):
        await use(bot, "plain")
        await use(bot, "plain", option("fail", 5, True))
        assert cog.log == ["check", "plain", "check", "CommandInvokeError"]
        cog.log.clear()
        await use(bot, "tag", option("add", 1, options=[option("name", 3, "x")]))
        await use(bot, "tag", option("show", 1))
        await bot.say("!tag add y")
        assert cog.log == ["check", ("add", "x", True), "check", ("show", "all"), ("add", "y", True)]
        cog.log.clear()
        options = [option("name", 3, "a", focused=True)]
        await use(bot, "tag", option("add", 1, options=options), kind=4)
        assert cog.log == [("suggest", "a")]
        await bot.remove_cog("Tags")
        assert bot.tree.get_commands() == []


async def test_a_group_cog_is_one_command(slash_server: FakeVeiled) -> None:
    class Settings(commands.GroupCog, group_name="settings"):
        """Changes settings."""

        def __init__(self, bot: commands.Bot) -> None:
            self.log: list[Any] = []

        @app_commands.command()
        async def show(self, interaction: Inter) -> None:
            self.log.append(isinstance(self, Settings))

        @commands.hybrid_command()
        async def reset(self, ctx: Ctx) -> None:
            self.log.append("reset")

    bot = CommandBot(slash_server)
    cog = Settings(bot)
    await bot.add_cog(cog, room=veiled.Object(ROOM_ID))
    assert bot.tree.get_commands() == []
    assert [command.name for command in bot.tree.get_commands(room=veiled.Object(ROOM_ID))] == ["settings"]
    assert cog.app_command.description == "Changes settings."
    async with running(bot):
        await use(bot, "settings", option("show", 1))
        await use(bot, "settings", option("reset", 1))
        await bot.say("!reset")
        assert cog.log == [True, "reset", "reset"]


def test_parameters_that_a_slash_command_cannot_have() -> None:
    async def many(ctx: Ctx, *names: str) -> None: ...

    async def greedy(ctx: Ctx, names: commands.Greedy[int]) -> None: ...

    for function in (many, greedy):
        with pytest.raises(TypeError, match="slash command"):
            commands.hybrid_command()(function)
        commands.hybrid_command(with_app_command=False)(function)


async def test_a_slash_command_is_not_added_halfway(slash_server: FakeVeiled) -> None:
    bot = CommandBot(slash_server)

    @bot.tree.command()
    async def taken(interaction: Inter) -> None: ...

    with pytest.raises(app_commands.CommandAlreadyRegistered):

        @bot.hybrid_command(name="taken")
        async def second(ctx: Ctx) -> None: ...

    assert bot.get_command("taken") is None


async def test_extension_unload_removes_slash_commands(
    slash_server: FakeVeiled, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = '''
from veiled import app_commands


@app_commands.command()
async def ping(interaction):
    """Answer."""


async def setup(bot):
    bot.tree.add_command(ping)
'''
    (tmp_path / "slash_extension.py").write_text(source)
    monkeypatch.syspath_prepend(tmp_path)
    bot = CommandBot(slash_server)
    await bot.load_extension("slash_extension")
    assert bot.tree.get_command("ping") is not None
    await bot.unload_extension("slash_extension")
    assert bot.tree.get_command("ping") is None
