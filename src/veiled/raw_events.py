from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from .payload import Payload

if TYPE_CHECKING:
    from .emoji import PartialEmoji
    from .message import Message
    from .thread import Thread

__all__ = (
    "RawBulkMessageDeleteEvent",
    "RawMessageDeleteEvent",
    "RawMessageUpdateEvent",
    "RawReactionActionEvent",
    "RawReactionClearEmojiEvent",
    "RawReactionClearEvent",
    "RawThreadDeleteEvent",
    "RawThreadUpdateEvent",
)


@dataclass(frozen=True, slots=True)
class RawMessageUpdateEvent:
    """An edited message. ``cached_message`` is the version before the edit, if the cache held it."""

    message_id: int
    lane_id: int
    room_id: int | None
    message: Message
    cached_message: Message | None
    data: Payload = field(repr=False)


@dataclass(frozen=True, slots=True)
class RawMessageDeleteEvent:
    """A deleted message."""

    message_id: int
    lane_id: int
    room_id: int | None
    cached_message: Message | None


@dataclass(frozen=True, slots=True)
class RawBulkMessageDeleteEvent:
    """Messages that one request deleted."""

    message_ids: set[int]
    lane_id: int
    room_id: int | None
    cached_messages: list[Message]


@dataclass(frozen=True, slots=True)
class RawReactionActionEvent:
    """A reaction that a user added or removed."""

    message_id: int
    lane_id: int
    room_id: int | None
    user_id: int
    emoji: PartialEmoji
    event_type: Literal["REACTION_ADD", "REACTION_REMOVE"]


@dataclass(frozen=True, slots=True)
class RawReactionClearEvent:
    """A message that lost all its reactions."""

    message_id: int
    lane_id: int
    room_id: int | None


@dataclass(frozen=True, slots=True)
class RawReactionClearEmojiEvent:
    """A message that lost every reaction with one emoji."""

    message_id: int
    lane_id: int
    room_id: int | None
    emoji: PartialEmoji


@dataclass(frozen=True, slots=True)
class RawThreadUpdateEvent:
    """A changed thread. This event also arrives for a thread that was not in the cache."""

    thread_id: int
    parent_id: int
    room_id: int
    thread: Thread
    data: Payload = field(repr=False)


@dataclass(frozen=True, slots=True)
class RawThreadDeleteEvent:
    """A deleted thread. ``thread`` is ``None`` if it was not in the cache."""

    thread_id: int
    parent_id: int
    room_id: int
    thread: Thread | None
