from __future__ import annotations

from datetime import datetime

from ..errors import NotFound
from ..http import Route
from ..lane import Lane
from ..payload import read_object, read_objects
from ..scheduled_event import EntityType, ScheduledEvent, event_body
from .base import RoomPart


class RoomEvents(RoomPart):
    """The scheduled events of a room."""

    async def create_scheduled_event(
        self,
        *,
        name: str,
        lane: Lane,
        start_time: datetime,
        end_time: datetime | None = None,
        description: str | None = None,
        location: str | None = None,
    ) -> ScheduledEvent:
        """Create an event.

        With ``location`` the event happens outside Veiled, and ``lane`` is the lane that shows it. Otherwise
        ``lane`` is the voice lane or the stage lane of the event. The start is at most 1 year from now, and
        the event takes at most 24 hours.
        """
        body = event_body(
            name=name, lane=lane, start_time=start_time, end_time=end_time, description=description
        )
        kind = EntityType.external if location is not None else EntityType.of(lane)
        body["locationType"] = kind.value
        if location is not None:
            body["externalLocation"] = location
        answer = await self._request("POST", "/events", json=body)
        return ScheduledEvent(self._self, read_object(answer, "event"))

    async def fetch_scheduled_events(self, *, limit: int = 100) -> list[ScheduledEvent]:
        """Load the events that are not cancelled. Veiled returns at most 100."""
        rows = read_objects(await self._request("GET", "/events", query={"limit": limit}), "events")
        return [ScheduledEvent(self._self, row) for row in rows]

    async def fetch_scheduled_event(self, event_id: int, /) -> ScheduledEvent:
        """Load an event of the room."""
        route = Route("GET", "/events/{event_id}", event_id=event_id)
        data = read_object(await self._state.http.request(route), "event")
        if data.get("roomId") != str(self.id):
            raise NotFound(404, f"The room has no event {event_id}.")
        return ScheduledEvent(self._self, data)
