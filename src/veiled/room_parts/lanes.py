from __future__ import annotations

from typing import Any, TypeVar

from ..http import Route
from ..lane import CategoryLane, ForumLane, Lane, LinkLane, StageLane, TextLane, VoiceLane, create_lane
from ..lane_options import new_lane_body
from ..lane_type import LaneType
from ..payload import read_object
from .base import RoomPart

LaneT = TypeVar("LaneT", bound=Lane)


class RoomLanes(RoomPart):
    """Creates the lanes of a room.

    Every method takes the options of :meth:`Lane.edit` for its type of lane. An unknown option raises
    :exc:`TypeError`.
    """

    async def create_text_lane(self, name: str, **options: Any) -> TextLane:
        """Create a text lane."""
        return await self._create_lane(LaneType.text, TextLane, name, options)

    async def create_voice_lane(self, name: str, **options: Any) -> VoiceLane:
        """Create a voice lane."""
        return await self._create_lane(LaneType.voice, VoiceLane, name, options)

    async def create_stage_lane(self, name: str, **options: Any) -> StageLane:
        """Create a stage lane."""
        return await self._create_lane(LaneType.stage, StageLane, name, options)

    async def create_forum(self, name: str, *, media: bool = False, **options: Any) -> ForumLane:
        """Create a forum lane, or a media lane. ``available_tags`` takes at most 20 new tags."""
        kind = LaneType.media if media else LaneType.forum
        return await self._create_lane(kind, ForumLane, name, options)

    async def create_category(self, name: str, **options: Any) -> CategoryLane:
        """Create a category."""
        return await self._create_lane(LaneType.category, CategoryLane, name, options)

    async def create_link_lane(self, name: str, *, url: str, **options: Any) -> LinkLane:
        """Create a lane that opens a URL."""
        return await self._create_lane(LaneType.link, LinkLane, name, {"url": url, **options})

    async def fetch_lane(self, lane_id: int, /) -> Lane:
        """Load a lane of the room."""
        route = Route("GET", "/lanes/{lane_id}", lane_id=lane_id)
        return create_lane(self._self, read_object(await self._state.http.request(route), "lane"))

    async def _create_lane(
        self, kind: LaneType, lane_class: type[LaneT], name: str, options: dict[str, Any]
    ) -> LaneT:
        body = new_lane_body(kind, {"name": name, **options})
        return lane_class(self._self, read_object(await self._request("POST", "/lanes", json=body), "lane"))
