from __future__ import annotations

import enum
from typing import Annotated, Any, Literal, Optional, Union

import pytest

import veiled
from veiled.ext import commands
from veiled.ext.commands.view import StringView

from .support.command_bot import CommandBot
from .support.fake_veiled import LANE_ID, MARA_ID, ROLE_ID, ROOM_ID, message_data, snowflake

Ctx = commands.Context[Any]


class Level(enum.Enum):
    LOW = "low"


class Point:
    @classmethod
    async def convert(cls, ctx: Ctx, argument: str) -> tuple[str, str]:
        return ("point", argument)


class Broken(commands.Converter[str]):
    async def convert(self, ctx: Ctx, argument: str) -> str:
        raise KeyError(argument)


def shout(argument: str) -> str:
    return argument.upper()


class Received:
    def __init__(self, bot: CommandBot) -> None:
        self.bot = bot
        self.values: Any = None

    async def run(self, callback: Any, text: str, **options: Any) -> Any:
        self.bot.remove_command("test")
        self.bot.command("test", **options)(callback)
        self.values = None
        await self.bot.say(f"!test {text}")
        return self.bot.errors.pop() if self.bot.errors else self.values


@pytest.fixture
def received(bot: CommandBot) -> Received:
    return Received(bot)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ('a "b c" d', ["a", "b c", "d"]),
        ("“b c” d", ["b c", "d"]),
        (r"a\"b", ['a"b']),
        (r'"a \" b"', ['a " b']),
        (r"back\slash", [r"back\slash"]),
        ('""', [""]),
        ("  a\n b ", ["a", "b"]),
        ("it's", ["it's"]),
    ],
)
def test_words(text: str, words: list[str]) -> None:
    view = StringView(text)
    found = []
    view.skip_ws()
    while not view.eof:
        found.append(view.get_quoted_word())
        view.skip_ws()
    assert found == words


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ('"a', commands.ExpectedClosingQuoteError),
        ('a"b', commands.UnexpectedQuoteError),
        ('"a"b', commands.InvalidEndOfQuotedStringError),
    ],
)
def test_broken_quotes(text: str, error: type[Exception]) -> None:
    with pytest.raises(error):
        StringView(text).get_quoted_word()


async def test_positional_and_rest(received: Received) -> None:
    async def callback(ctx: Ctx, a: int, b: float = 1.5, *, rest: str = "none") -> None:
        received.values = (a, b, rest)

    assert await received.run(callback, "1") == (1, 1.5, "none")
    assert await received.run(callback, '1 2  the "rest" of it ') == (1, 2.0, 'the "rest" of it')
    assert isinstance(await received.run(callback, ""), commands.MissingRequiredArgument)
    error = await received.run(callback, "x")
    assert isinstance(error, commands.BadArgument)
    assert str(error) == 'Converting to "int" failed for parameter "a".'


async def test_options(received: Received) -> None:
    async def one(ctx: Ctx, a: str) -> None:
        received.values = a

    async def many(ctx: Ctx, *numbers: int) -> None:
        received.values = numbers

    async def raw(ctx: Ctx, *, text: str) -> None:
        received.values = text

    assert await received.run(one, "a b") == "a"
    assert isinstance(await received.run(one, "a b", ignore_extra=False), commands.TooManyArguments)
    assert await received.run(many, "1 2 3") == (1, 2, 3)
    assert await received.run(many, "") == ()
    error = await received.run(many, "", require_var_positional=True)
    assert isinstance(error, commands.MissingRequiredArgument)
    assert await received.run(raw, "  a  ", rest_is_raw=True) == "   a  "


async def test_optional_union_and_literal(received: Received) -> None:
    async def optional(ctx: Ctx, amount: Optional[int] = 99, *, liquid: str = "beer") -> None:  # noqa: UP045
        received.values = (amount, liquid)

    async def no_default(ctx: Ctx, amount: int | None, rest: str) -> None:
        received.values = (amount, rest)

    async def union(ctx: Ctx, value: Union[int, bool]) -> None:  # noqa: UP007
        received.values = value

    async def literal(ctx: Ctx, kind: Literal["buy", "sell", 3]) -> None:
        received.values = kind

    assert await received.run(optional, "water") == (99, "water")
    assert await received.run(optional, "5 water") == (5, "water")
    assert await received.run(no_default, "water") == (None, "water")
    assert await received.run(union, "yes") is True
    assert isinstance(await received.run(union, "maybe"), commands.BadUnionArgument)
    assert await received.run(literal, "sell") == "sell"
    assert await received.run(literal, "3") == 3
    assert isinstance(await received.run(literal, "steal"), commands.BadLiteralArgument)


async def test_greedy(received: Received) -> None:
    async def callback(ctx: Ctx, numbers: commands.Greedy[int], *, rest: str = "") -> None:
        received.values = (numbers, rest)

    assert await received.run(callback, "1 2 three 4") == ([1, 2], "three 4")
    assert await received.run(callback, "three") == ([], "three")
    for wrong in (str, None, int | None):
        with pytest.raises(TypeError):
            commands.Greedy.__class_getitem__(wrong)


async def test_custom_converters(received: Received) -> None:
    async def callback(
        ctx: Ctx,
        a: shout,  # type: ignore[valid-type]
        b: Annotated[str, shout],
        c: Point,
        d: Level,
    ) -> None:
        received.values = (a, b, c, d)

    async def limited(ctx: Ctx, size: commands.Range[int, 1, 10], name: commands.Range[str, None, 3]) -> None:
        received.values = (size, name)

    assert await received.run(callback, "a b c low") == ("A", "B", ("point", "c"), Level.LOW)
    assert isinstance(await received.run(callback, "a b c high"), commands.BadArgument)
    assert await received.run(limited, "10 abc") == (10, "abc")
    assert isinstance(await received.run(limited, "11 abc"), commands.RangeError)
    assert isinstance(await received.run(limited, "1 abcd"), commands.RangeError)

    async def broken(ctx: Ctx, a: Broken) -> None:
        pass

    error = await received.run(broken, "x")
    assert isinstance(error, commands.ConversionError)
    assert isinstance(error.original, KeyError)


async def test_parameter_defaults(received: Received) -> None:
    async def callback(
        ctx: Ctx,
        user: veiled.User = commands.Author,
        lane: veiled.TextLane = commands.CurrentLane,
        size: int = commands.parameter(default=lambda ctx: 3, displayed_default="three"),
    ) -> None:
        received.values = (user.id, lane.id, size)

    assert await received.run(callback, "") == (MARA_ID, LANE_ID, 3)
    command = received.bot.get_command("test")
    assert command is not None
    assert command.signature == "[user=<you>] [lane=<this lane>] [size=three]"


async def test_veiled_models(received: Received) -> None:
    async def callback(
        ctx: Ctx, user: veiled.User, lane: veiled.TextLane, role: veiled.Role, color: veiled.Color
    ) -> None:
        received.values = (user.id, lane.id, role.id, color.value)

    expected = (MARA_ID, LANE_ID, ROLE_ID, 0xFF0000)
    assert await received.run(callback, f"<@{MARA_ID}> <#{LANE_ID}> <@&{ROLE_ID}> #ff0000") == expected
    assert await received.run(callback, "mara general @everyone rgb(255,0,0)") == expected
    assert await received.run(callback, f"Mara {LANE_ID} {ROLE_ID} 0xff0000") == expected
    assert isinstance(await received.run(callback, "nobody"), commands.UserNotFound)
    assert isinstance(await received.run(callback, f"{snowflake(77)}"), commands.UserNotFound)
    assert isinstance(await received.run(callback, "mara Talk"), commands.LaneNotFound)
    assert isinstance(await received.run(callback, "mara general x"), commands.RoleNotFound)
    assert isinstance(await received.run(callback, "mara general @everyone pink"), commands.BadColorArgument)

    async def room(ctx: Ctx, room: veiled.Room, thing: veiled.Object) -> None:
        received.values = (room.id, thing.id)

    assert await received.run(room, f"First <@{MARA_ID}>") == (ROOM_ID, MARA_ID)
    assert isinstance(await received.run(room, "Second"), commands.RoomNotFound)
    assert isinstance(await received.run(room, "First x"), commands.ObjectNotFound)


async def test_messages(received: Received) -> None:
    async def callback(ctx: Ctx, message: veiled.Message, partial: veiled.PartialMessage) -> None:
        received.values = (message.id, partial.id, partial.lane)

    target = snowflake(500)
    route = f"GET /lanes/{LANE_ID}/messages"
    received.bot.server.reply(route, {"messages": [message_data(target)]})
    text = f"{target} {LANE_ID}-{target}"
    assert await received.run(callback, text) == (target, target, received.bot.get_lane(LANE_ID))
    received.bot.server.reply(route, {"messages": []})
    assert isinstance(await received.run(callback, text), commands.MessageNotFound)


async def test_attachments(received: Received, bot: CommandBot) -> None:
    @bot.command()
    async def upload(ctx: Ctx, first: veiled.Attachment, rest: commands.Greedy[veiled.Attachment]) -> None:
        received.values = (first.filename, [item.filename for item in rest])

    def file(name: str) -> dict[str, Any]:
        return {"id": str(snowflake(5)), "filename": name, "url": f"/files/{name}", "size": 1}

    await bot.say("!upload", attachments=[file("a"), file("b"), file("c")])
    assert received.values == ("a", ["b", "c"])
    await bot.say("!upload")
    assert isinstance(bot.error(), commands.MissingRequiredAttachment)


async def test_clean_content(received: Received) -> None:
    async def callback(ctx: Ctx, *, text: commands.clean_content(fix_lane_mentions=True)) -> None:  # type: ignore[valid-type]
        received.values = text

    text = f"<@{MARA_ID}> <@&{ROLE_ID}> <#{LANE_ID}> @here"
    cleaned = await received.run(callback, text)
    assert cleaned == "@Mara @\u200beveryone #general @\u200bhere"


class Search(commands.FlagConverter, case_insensitive=True):
    query: str
    limit: int = 10
    tags: list[str] = commands.flag(name="tag", aliases=["t"], default=lambda ctx: [])
    size: tuple[int, int] | None
    level: Optional[int] = commands.flag(max_args=1, override=True)  # noqa: UP045


class Posix(commands.FlagConverter, prefix="--", delimiter=" "):
    force: bool = False
    name: str = "x"


async def test_flags(received: Received) -> None:
    async def callback(ctx: Ctx, *, flags: Search) -> None:
        received.values = dict(flags)

    values = await received.run(callback, "QUERY: two words tag: a t: b size: 3 4 level: 1 level: 2")
    assert values == {"query": "two words", "limit": 10, "tag": ["a", "b"], "size": (3, 4), "level": 2}
    assert isinstance(await received.run(callback, "limit: 3"), commands.MissingRequiredFlag)
    assert isinstance(await received.run(callback, "query: a limit: x"), commands.BadFlagArgument)
    assert isinstance(await received.run(callback, "query: a query: b"), commands.TooManyFlags)
    assert isinstance(await received.run(callback, "query:"), commands.MissingFlagArgument)

    async def posix(ctx: Ctx, *, flags: Posix) -> None:
        received.values = (flags.force, flags.name)

    assert await received.run(posix, "--force yes --name a b") == (True, "a b")
    assert await received.run(posix, "") == (False, "x")
