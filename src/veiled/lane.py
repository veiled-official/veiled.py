from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

from .messageable import Messageable
from .object import Object
from .payload import Payload, optional_id, optional_str, read_id, read_int, read_str

if TYPE_CHECKING:
    from .room import Room

__all__ = ("CategoryLane", "ForumLane", "Lane", "LaneType", "LinkLane", "StageLane", "TextLane", "VoiceLane")


class LaneType(Enum):
    """The type of a lane."""

    text = "TEXT"
    voice = "VOICE"
    stage = "STAGE"
    forum = "FORUM"
    media = "MEDIA"
    category = "CATEGORY"
    link = "LINK"
    unknown = "UNKNOWN"

    @classmethod
    def _missing_(cls, value: object) -> LaneType:
        return cls.unknown


LANE_TYPE_NUMBERS = {
    LaneType.text: 0,
    LaneType.voice: 2,
    LaneType.category: 4,
    LaneType.stage: 13,
    LaneType.forum: 15,
    LaneType.media: 16,
}


class Lane(Object):
    """Base class of every lane in a room."""

    def __init__(self, room: Room, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self.room = room
        self._update(data)

    def _update(self, data: Payload) -> None:
        self.name = read_str(data, "name")
        self.type = LaneType(read_str(data, "type"))
        self.position = read_int(data, "position")
        self.category_id = optional_id(data, "parentId")
        self.nsfw = data.get("isNSFW") is True

    @property
    def category(self) -> CategoryLane | None:
        """The category that holds the lane."""
        parent = None if self.category_id is None else self.room.get_lane(self.category_id)
        return parent if isinstance(parent, CategoryLane) else None

    @property
    def mention(self) -> str:
        """The text that links to the lane."""
        return f"<#{self.id}>"

    def is_nsfw(self) -> bool:
        """Return whether the lane is age-restricted."""
        return self.nsfw

    def __str__(self) -> str:
        return self.name


class _TopicLane(Lane):
    def _update(self, data: Payload) -> None:
        super()._update(data)
        self.topic = optional_str(data, "topic")
        self.slowmode_delay = read_int(data, "slowmode")


class _MessageLane(Messageable, _TopicLane):
    def __init__(self, room: Room, data: Payload) -> None:
        super().__init__(room, data)
        self._state = room._state

    @property
    def _lane_id(self) -> int:
        return self.id

    @property
    def _room(self) -> Room:
        return self.room


class TextLane(_MessageLane):
    """A text lane."""


class VoiceLane(_MessageLane):
    """A voice lane."""


class StageLane(_MessageLane):
    """A stage lane."""


class ForumLane(_TopicLane):
    """A forum lane or a media lane."""

    def is_media(self) -> bool:
        """Return whether this is a media lane."""
        return self.type is LaneType.media


class CategoryLane(Lane):
    """A category that groups lanes."""

    @property
    def lanes(self) -> list[Lane]:
        """The lanes in the category, in display order."""
        return [lane for lane in self.room.lanes if lane.category_id == self.id]


class LinkLane(Lane):
    """A lane that opens a URL."""

    def _update(self, data: Payload) -> None:
        super()._update(data)
        self.url = optional_str(data, "url")


_LANE_CLASSES: dict[LaneType, type[Lane]] = {
    LaneType.text: TextLane,
    LaneType.voice: VoiceLane,
    LaneType.stage: StageLane,
    LaneType.forum: ForumLane,
    LaneType.media: ForumLane,
    LaneType.category: CategoryLane,
    LaneType.link: LinkLane,
}


def create_lane(room: Room, data: Payload) -> Lane:
    return _LANE_CLASSES.get(LaneType(read_str(data, "type")), Lane)(room, data)
