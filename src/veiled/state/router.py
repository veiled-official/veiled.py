from __future__ import annotations

from collections.abc import Awaitable, Callable

from ..gateway import GatewayEvent
from ..payload import read_id
from .feed import Feed
from .interaction_events import InteractionEvents
from .lane_events import LaneEvents
from .loader import RoomLoader
from .sync import Emission


class EventRouter:
    """Applies gateway events to the cache and returns the client events to dispatch."""

    def __init__(
        self, loader: RoomLoader, lane_events: LaneEvents, interactions: InteractionEvents, feed: Feed
    ) -> None:
        self._feed = feed
        self._lane_events = lane_events
        self._interactions = interactions
        self._room_actions: dict[str, Callable[[int], Awaitable[list[Emission]]]] = {
            "BOT_ROOM_ADD": loader.add_room,
            "BOT_ROOM_REMOVE": loader.remove_room,
            "ROOM_UPDATE": loader.refresh_room,
            "ROOM_DELETE": loader.remove_room,
            "LANE_CREATE": loader.refresh_lanes,
            "LANE_UPDATE": loader.refresh_lanes,
            "LANE_DELETE": loader.refresh_lanes,
            "LANE_REORDER": loader.refresh_lanes,
            "ROLE_CREATE": loader.refresh_roles,
            "ROLE_UPDATE": loader.refresh_roles,
            "ROLE_DELETE": loader.refresh_roles,
            "ROLE_POSITIONS_UPDATE": loader.refresh_roles,
        }

    async def route(self, event: GatewayEvent) -> list[Emission]:
        if event.name == "INTERACTION_CREATE":
            return self._interactions.receive(event.payload)
        if self._feed.handles(event):
            return await self._feed.route(event)
        action = self._room_actions.get(event.name)
        if action is None:
            return await self._lane_events.route(event)
        return await action(read_id(event.payload, "roomId"))
