from __future__ import annotations

from enum import Enum

__all__ = ("LaneType",)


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
