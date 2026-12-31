from __future__ import annotations

import asyncio
from collections import defaultdict

from ..gateway import GatewayEvent
from ..messageable import Messageable, PartialMessageable
from ..payload import Payload, optional_id, read_id
from .cache import RoomCache
from .connection import ConnectionState
from .loader import RoomLoader
from .message_events import MessageEvents
from .reaction_events import ReactionEvents
from .sync import Emission


class LaneEvents:
    """Finds the lane of a message event and handles the events of one lane in order."""

    def __init__(self, state: ConnectionState, cache: RoomCache, loader: RoomLoader) -> None:
        self._state = state
        self._cache = cache
        self._loader = loader
        self._actions = {**MessageEvents(state).actions, **ReactionEvents(state).actions}
        self._locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def route(self, event: GatewayEvent) -> list[Emission]:
        action = self._actions.get(event.name)
        if action is None:
            return []
        nested = event.payload.get("message")
        data = {**event.payload, **nested} if isinstance(nested, dict) else event.payload
        lane_id = read_id(data, "laneId")
        async with self._locks[lane_id]:
            lane, changes = await self._find_lane(lane_id, data)
            return [*changes, *await action(lane, data)]

    async def _find_lane(self, lane_id: int, data: Payload) -> tuple[Messageable, list[Emission]]:
        nested = data.get("lane")
        room_id = optional_id(data, "roomId") or optional_id(
            nested if isinstance(nested, dict) else {}, "roomId"
        )
        lane = self._cache.get_lane(lane_id)
        changes: list[Emission] = []
        if lane is None and room_id is not None:
            changes = await self._loader.refresh_lanes(room_id)
            lane = self._cache.get_lane(lane_id)
        if isinstance(lane, Messageable):
            return lane, changes
        room = lane.room if lane else self._cache.rooms.get(room_id or 0)
        return PartialMessageable(self._state, lane_id=lane_id, room=room), changes
