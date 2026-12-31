from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Generic, TypeVar

from ...color import Color
from ...emoji import PartialEmoji
from ...errors import Forbidden, HTTPException, NotFound
from ...invite import Invite
from ...lane import CategoryLane, ForumLane, Lane, StageLane, TextLane, VoiceLane
from ...member import Member
from ...message import Message, PartialMessage
from ...messageable import Messageable
from ...object import Object
from ...role import Role
from ...room import Room
from ...thread import Thread
from ...user import User
from .converter import MODEL_CONVERTERS, Converter
from .errors import (
    BadArgument,
    BadColorArgument,
    BadInviteArgument,
    LaneNotFound,
    MemberNotFound,
    MessageNotFound,
    NoPrivateMessage,
    ObjectNotFound,
    PartialEmojiConversionFailure,
    RoleNotFound,
    RoomNotFound,
    ThreadNotFound,
    UserNotFound,
)

if TYPE_CHECKING:
    from .bot import Bot
    from .context import Context

__all__ = (
    "CategoryLaneConverter",
    "ColorConverter",
    "ColourConverter",
    "ForumLaneConverter",
    "InviteConverter",
    "LaneConverter",
    "MemberConverter",
    "MessageConverter",
    "ObjectConverter",
    "PartialEmojiConverter",
    "PartialMessageConverter",
    "RoleConverter",
    "RoomConverter",
    "StageLaneConverter",
    "TextLaneConverter",
    "ThreadConverter",
    "UserConverter",
    "VoiceLaneConverter",
    "clean_content",
)

NamedT = TypeVar("NamedT", Lane, Role, Room)
LaneT = TypeVar("LaneT", bound=Lane)

ID = r"([0-9]{15,20})"


def _read_id(argument: str, mention: str = "") -> int | None:
    match = re.fullmatch(f"{ID}|<{mention}{ID}>" if mention else ID, argument)
    return int(next(group for group in match.groups() if group)) if match else None


def _by_name(items: Iterable[NamedT], name: str) -> NamedT | None:
    return next((item for item in items if item.name == name), None)


class ObjectConverter(Converter[Object]):
    """Converts an ID or a mention to an :class:`veiled.Object`."""

    async def convert(self, ctx: Context[Bot], argument: str) -> Object:
        found = _read_id(argument, "(?:@[!&]?|#)")
        if found is None:
            raise ObjectNotFound(argument)
        return Object(found)


class UserConverter(Converter[User]):
    """Converts an ID, a mention or the name of a user that the bot knows. An unknown ID is loaded."""

    async def convert(self, ctx: Context[Bot], argument: str) -> User:
        user_id = _read_id(argument, "@!?")
        if user_id is None:
            user = ctx.bot._find_user(argument.removeprefix("@"))
        else:
            user = ctx.bot.get_user(user_id) or await self._fetch(ctx, user_id)
        if user is None:
            raise UserNotFound(argument)
        return user

    async def _fetch(self, ctx: Context[Bot], user_id: int) -> User | None:
        try:
            return await ctx.bot.fetch_user(user_id)
        except HTTPException:
            return None


class MemberConverter(Converter[Member]):
    """Converts an ID, a mention, a username, a nickname or a display name to a member of the room.

    A member that is not in the cache is loaded.
    """

    async def convert(self, ctx: Context[Bot], argument: str) -> Member:
        if ctx.room is None:
            raise NoPrivateMessage
        user_id = _read_id(argument, "@!?")
        name = argument.removeprefix("@")
        room = ctx.room
        member = room.get_member_named(name) if user_id is None else room.get_member(user_id)
        if member is None and user_id is None and name:
            found = await room.query_members(name, limit=100)
            member = next((item for item in found if name in (item.name, item.nick, item.global_name)), None)
        elif member is None and user_id is not None:
            member = await self._fetch(ctx.room, user_id)
        if member is None:
            raise MemberNotFound(argument)
        return member

    async def _fetch(self, room: Room, user_id: int) -> Member | None:
        try:
            return await room.fetch_member(user_id)
        except HTTPException:
            return None


class InviteConverter(Converter[Invite]):
    """Converts the code or the address of an invite."""

    async def convert(self, ctx: Context[Bot], argument: str) -> Invite:
        try:
            return await ctx.bot.fetch_invite(argument)
        except HTTPException:
            raise BadInviteArgument(argument) from None


class ThreadConverter(Converter[Thread]):
    """Converts an ID, a mention or the name of a known thread. An unknown ID is loaded."""

    async def convert(self, ctx: Context[Bot], argument: str) -> Thread:
        if ctx.room is None:
            raise NoPrivateMessage
        thread_id = _read_id(argument, "#")
        if thread_id is None:
            thread = next((item for item in ctx.room.threads if item.name == argument), None)
        else:
            thread = ctx.room.get_thread(thread_id) or await self._fetch(ctx.room, thread_id)
        if thread is None:
            raise ThreadNotFound(argument)
        return thread

    async def _fetch(self, room: Room, thread_id: int) -> Thread | None:
        try:
            return await room.fetch_thread(thread_id)
        except HTTPException:
            return None


class PartialMessageConverter(Converter[PartialMessage]):
    """Converts a message ID, or ``<lane ID>-<message ID>``."""

    async def convert(self, ctx: Context[Bot], argument: str) -> PartialMessage:
        lane, message_id = _find_message(ctx, argument)
        return lane.get_partial_message(message_id)


class MessageConverter(Converter[Message]):
    """Converts a message ID, or ``<lane ID>-<message ID>``. The message is loaded if it is not cached."""

    async def convert(self, ctx: Context[Bot], argument: str) -> Message:
        lane, message_id = _find_message(ctx, argument)
        cached = next((item for item in ctx.bot.cached_messages if item.id == message_id), None)
        if cached is not None and cached.lane._lane_id == lane._lane_id:
            return cached
        try:
            return await lane.fetch_message(message_id)
        except NotFound:
            raise MessageNotFound(argument) from None
        except Forbidden as error:
            raise BadArgument(f"I cannot read the messages in {lane}.") from error


def _find_message(ctx: Context[Bot], argument: str) -> tuple[Messageable, int]:
    match = re.fullmatch(rf"(?:{ID}-)?{ID}", argument)
    if match is None:
        raise MessageNotFound(argument)
    if match[1] is None:
        return ctx.lane, int(match[2])
    lane = ctx.room.get_lane(int(match[1])) if ctx.room else None
    if not isinstance(lane, Messageable):
        raise LaneNotFound(match[1])
    return lane, int(match[2])


class _LaneConverter(Converter[LaneT], Generic[LaneT]):
    _kind: type[Lane] = Lane

    async def convert(self, ctx: Context[Bot], argument: str) -> LaneT:
        if ctx.room is None:
            raise NoPrivateMessage
        lane_id = _read_id(argument, "#")
        lanes = [lane for lane in ctx.room.lanes if isinstance(lane, self._kind)]
        lane = _by_name(lanes, argument) if lane_id is None else ctx.room.get_lane(lane_id)
        if not isinstance(lane, self._kind):
            raise LaneNotFound(argument)
        return lane  # type: ignore[return-value]


class LaneConverter(_LaneConverter[Lane]):
    """Converts an ID, a mention or a name to a lane of the room."""


class TextLaneConverter(_LaneConverter[TextLane]):
    """Converts an ID, a mention or a name to a text lane of the room."""

    _kind = TextLane


class VoiceLaneConverter(_LaneConverter[VoiceLane]):
    """Converts an ID, a mention or a name to a voice lane of the room."""

    _kind = VoiceLane


class StageLaneConverter(_LaneConverter[StageLane]):
    """Converts an ID, a mention or a name to a stage lane of the room."""

    _kind = StageLane


class ForumLaneConverter(_LaneConverter[ForumLane]):
    """Converts an ID, a mention or a name to a forum lane of the room."""

    _kind = ForumLane


class CategoryLaneConverter(_LaneConverter[CategoryLane]):
    """Converts an ID, a mention or a name to a category of the room."""

    _kind = CategoryLane


class RoomConverter(Converter[Room]):
    """Converts an ID or a name to a room of the bot."""

    async def convert(self, ctx: Context[Bot], argument: str) -> Room:
        room_id = _read_id(argument)
        room = None if room_id is None else ctx.bot.get_room(room_id)
        room = room or _by_name(ctx.bot.rooms, argument)
        if room is None:
            raise RoomNotFound(argument)
        return room


class RoleConverter(Converter[Role]):
    """Converts an ID, a mention or a name to a role of the room."""

    async def convert(self, ctx: Context[Bot], argument: str) -> Role:
        if ctx.room is None:
            raise NoPrivateMessage
        role_id = _read_id(argument, "@&")
        role = _by_name(ctx.room.roles, argument) if role_id is None else ctx.room.get_role(role_id)
        if role is None:
            raise RoleNotFound(argument)
        return role


class ColorConverter(Converter[Color]):
    """Converts ``#ff0000``, ``0xff0000``, ``rgb(255, 0, 0)`` or a name such as ``red``."""

    _names = ("blue", "default", "gold", "green", "orange", "purple", "red", "teal")

    async def convert(self, ctx: Context[Bot], argument: str) -> Color:
        text = argument.strip().lower()
        parts = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", text)
        try:
            if parts:
                return Color.from_rgb(int(parts[1]), int(parts[2]), int(parts[3]))
            if text in self._names:
                named: Callable[[], Color] = getattr(Color, text)
                return named()
            return Color.from_str(text)
        except ValueError:
            raise BadColorArgument(argument) from None


ColourConverter = ColorConverter


class PartialEmojiConverter(Converter[PartialEmoji]):
    """Converts a custom emoji such as ``<:name:123>``."""

    async def convert(self, ctx: Context[Bot], argument: str) -> PartialEmoji:
        emoji = PartialEmoji.from_str(argument)
        if emoji.is_unicode_emoji():
            raise PartialEmojiConversionFailure(argument)
        return emoji


class clean_content(Converter[str]):  # noqa: N801
    """Replaces mentions with names, so that the text notifies nobody.

    ``fix_lane_mentions`` also replaces lane links with lane names.
    """

    def __init__(self, *, fix_lane_mentions: bool = False) -> None:
        self.fix_lane_mentions = fix_lane_mentions

    async def convert(self, ctx: Context[Bot], argument: str) -> str:
        def replace(match: re.Match[str]) -> str:
            kind, found = match[1], int(match[2])
            if kind == "#":
                lane = ctx.room.get_lane(found) if ctx.room else None
                return f"#{lane.name if lane else 'deleted-lane'}" if self.fix_lane_mentions else match[0]
            if kind == "@&":
                role = ctx.room.get_role(found) if ctx.room else None
                return f"@{role.name.removeprefix('@') if role else 'deleted-role'}"
            user = (ctx.room and ctx.room.get_member(found)) or ctx.bot.get_user(found)
            return f"@{user.display_name if user else 'deleted-user'}"

        text = re.sub(rf"<(@[!&]?|#){ID}>", replace, argument)
        return re.sub(r"@(everyone|here|[!&]?[0-9]{15,20})", "@\u200b\\1", text)


MODEL_CONVERTERS.update(
    {
        CategoryLane: CategoryLaneConverter,
        Color: ColorConverter,
        ForumLane: ForumLaneConverter,
        Invite: InviteConverter,
        Lane: LaneConverter,
        Member: MemberConverter,
        Message: MessageConverter,
        Object: ObjectConverter,
        PartialEmoji: PartialEmojiConverter,
        PartialMessage: PartialMessageConverter,
        Role: RoleConverter,
        Room: RoomConverter,
        StageLane: StageLaneConverter,
        TextLane: TextLaneConverter,
        Thread: ThreadConverter,
        User: UserConverter,
        VoiceLane: VoiceLaneConverter,
    }
)
