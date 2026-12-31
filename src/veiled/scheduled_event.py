from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any

from .asset import read_asset
from .http import Route
from .lane import Lane, StageLane, VoiceLane
from .member import read_time
from .object import Object
from .payload import (
    Payload,
    optional_id,
    optional_str,
    read_id,
    read_int,
    read_object,
    read_objects,
    read_str,
)
from .utils import MISSING

if TYPE_CHECKING:
    from .room import Room
    from .user import User

__all__ = ("EntityType", "EventStatus", "ScheduledEvent")

PAGE_SIZE = 100


class EntityType(Enum):
    """Where a scheduled event happens."""

    stage_instance = "STAGE"
    voice = "VOICE"
    external = "EXTERNAL"

    @classmethod
    def of(cls, lane: Lane) -> EntityType:
        """Return the type for an event in a lane."""
        if isinstance(lane, VoiceLane):
            return cls.voice
        if isinstance(lane, StageLane):
            return cls.stage_instance
        raise TypeError("An event without a location needs a voice lane or a stage lane.")


class EventStatus(Enum):
    """The status of a scheduled event."""

    scheduled = "SCHEDULED"
    cancelled = "CANCELLED"
    canceled = "CANCELLED"
    unknown = "UNKNOWN"

    @classmethod
    def _missing_(cls, value: object) -> EventStatus:
        return cls.unknown


class ScheduledEvent(Object):
    """An event in the calendar of a room. ``user_count`` is the number of users who respond to it."""

    def __init__(self, room: Room, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self.room = room
        self.name = read_str(data, "name")
        self.description = optional_str(data, "description")
        self.lane_id = optional_id(data, "laneId")
        self.creator_id = optional_id(data, "creatorId")
        self.entity_type = EntityType(read_str(data, "locationType"))
        self.location = optional_str(data, "externalLocation")
        self.start_time = datetime.fromisoformat(read_str(data, "scheduledStartAt"))
        self.end_time = read_time(data, "scheduledEndAt")
        self.timezone = optional_str(data, "timezone")
        self.status = EventStatus(read_str(data, "status"))
        self.user_count = read_int(data, "rsvpCount")
        self.series_id = optional_id(data, "seriesId")
        self.cover_image = read_asset(room._state, data, "coverImage")

    @property
    def lane(self) -> Lane | None:
        """The lane of the event, if it is in the cache."""
        return None if self.lane_id is None else self.room.get_lane(self.lane_id)

    async def edit(
        self,
        *,
        name: str = MISSING,
        description: str | None = MISSING,
        lane: Lane = MISSING,
        start_time: datetime = MISSING,
        end_time: datetime | None = MISSING,
        location: str | None = MISSING,
    ) -> ScheduledEvent:
        """Edit the event and return the new version.

        ``location`` moves the event outside Veiled. ``location=None`` with ``lane`` moves it into a voice
        lane or a stage lane. In a series, the edit changes only this event.
        """
        body = event_body(
            name=name, description=description, lane=lane, start_time=start_time, end_time=end_time
        )
        if location is not MISSING and location is not None:
            body.update(locationType=EntityType.external.value, externalLocation=location)
        elif location is None:
            if lane is MISSING:
                raise TypeError("location=None needs the new lane of the event.")
            body.update(locationType=EntityType.of(lane).value, externalLocation=None)
        elif lane is not MISSING and self.entity_type is not EntityType.external:
            body["locationType"] = EntityType.of(lane).value
        if not body:
            raise TypeError("Pass at least one option.")
        return ScheduledEvent(self.room, read_object(await self._request("PATCH", "", json=body), "event"))

    async def cancel(self) -> None:
        """Cancel the event. Veiled keeps a cancelled event and has no way to delete it."""
        await self._request("DELETE", "")

    async def users(self, *, limit: int | None = None, after: Object | None = None) -> AsyncIterator[User]:
        """Load the users who respond to the event. A cached member is a :class:`Member`."""
        state = self.room._state
        cursor = after.id if after else None
        while limit is None or limit > 0:
            size = PAGE_SIZE if limit is None else min(limit, PAGE_SIZE)
            query = {"limit": size} if cursor is None else {"limit": size, "after": cursor}
            rows = read_objects(await self._request("GET", "/users", query=query), "users")
            for row in rows:
                user = state.users.store_public(read_object(row, "user"))
                cursor = user.id
                yield self.room.get_member(user.id) or user
            if len(rows) < size:
                return
            limit = None if limit is None else limit - size

    async def _request(self, method: str, path: str, *, json: object = None, query: Any = None) -> object:
        route = Route(method, "/events/{event_id}" + path, event_id=self.id)
        return await self.room._state.http.request(route, json=json, query=query)

    def __str__(self) -> str:
        return self.name


def event_body(
    *, name: str, description: str | None, lane: Lane, start_time: datetime, end_time: datetime | None
) -> Payload:
    body: Payload = {
        "name": name,
        "description": description,
        "laneId": MISSING if lane is MISSING else str(lane.id),
        "scheduledStartAt": _time_text(start_time),
        "scheduledEndAt": None if end_time is None else _time_text(end_time),
    }
    return {key: value for key, value in body.items() if value is not MISSING}


def _time_text(value: datetime) -> Any:
    if value is MISSING:
        return MISSING
    if value.tzinfo is None:
        raise ValueError("The times of an event need a time zone.")
    return value.isoformat()
