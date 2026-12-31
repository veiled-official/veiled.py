from __future__ import annotations

from collections.abc import Callable
from enum import Enum
from typing import Any

from .forum import emoji_fields, new_tag
from .lane_type import LaneType
from .overwrites import new_overwrites
from .payload import Payload

EVERY_LANE = frozenset(("name", "position", "overwrites", "reason"))
AUDIO = frozenset(("bitrate", "user_limit", "nsfw", "category"))
FORUM = frozenset(
    """
    topic slowmode_delay nsfw category default_thread_slowmode_delay default_reaction_emoji
    default_sort_order default_layout require_tag
    """.split()
)

OPTIONS: dict[LaneType, frozenset[str]] = {
    LaneType.text: frozenset(("topic", "slowmode_delay", "nsfw", "category")),
    LaneType.voice: AUDIO | {"slowmode_delay"},
    LaneType.stage: AUDIO | {"topic"},
    LaneType.forum: FORUM,
    LaneType.media: FORUM,
    LaneType.category: frozenset(),
    LaneType.link: frozenset(("url", "category")),
}
KEYS = {
    "name": "name",
    "position": "position",
    "reason": "reason",
    "topic": "topic",
    "url": "url",
    "slowmode_delay": "slowmode",
    "nsfw": "isNSFW",
    "user_limit": "userLimit",
    "default_thread_slowmode_delay": "defaultThreadRateLimitPerUser",
    "require_tag": "requireTags",
}


def _enum_value(value: Enum) -> object:
    return value.value


CONVERTED: dict[str, Callable[[Any], Payload]] = {
    "category": lambda value: {"parentId": str(value.id) if value else None},
    "bitrate": lambda value: {"bitrateKbps": value // 1000},
    "default_reaction_emoji": lambda value: emoji_fields(value, "defaultReactionEmoji"),
    "default_sort_order": lambda value: {"defaultSortOrder": _enum_value(value)},
    "default_layout": lambda value: {"defaultForumLayout": _enum_value(value)},
    "available_tags": lambda value: {"availableTags": [new_tag(tag) for tag in value]},
}


def new_lane_body(kind: LaneType, options: dict[str, Any]) -> Payload:
    """Build the request for a new lane. An option with the value ``None`` is left out."""
    allowed = OPTIONS[kind] | ({"available_tags"} if kind in (LaneType.forum, LaneType.media) else set())
    given = {name: value for name, value in options.items() if value is not None}
    _refuse_unknown(kind, options, allowed)
    return {"type": kind.value, **_convert(given, "targetType")}


def edit_lane_body(kind: LaneType, options: dict[str, Any]) -> Payload:
    """Build an edit. Veiled drops unknown options without an error, so they raise here."""
    _refuse_unknown(kind, options, OPTIONS.get(kind, frozenset()))
    given = {name: value for name, value in options.items() if name != "reason" or value is not None}
    if not given.keys() - {"reason"}:
        raise TypeError("Pass at least one option.")
    return _convert(given, "type")


def _refuse_unknown(kind: LaneType, options: dict[str, Any], allowed: frozenset[str]) -> None:
    unknown = options.keys() - EVERY_LANE - allowed
    if unknown:
        raise TypeError(f"A {kind.name} lane has no option {', '.join(sorted(unknown))}.")


def _convert(options: dict[str, Any], type_key: str) -> Payload:
    body: Payload = {}
    for name, value in options.items():
        if name == "overwrites":
            body["permissionOverwrites"] = new_overwrites(value, type_key)
        elif name in CONVERTED:
            body.update(CONVERTED[name](value))
        else:
            body[KEYS[name]] = value
    return body
