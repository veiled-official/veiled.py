from __future__ import annotations

from ..gateway import GatewayEvent
from ..payload import read_id
from .cache import RoomCache
from .connection import ConnectionState
from .member_events import MemberEvents, RoomAction
from .room_feed import RoomFeed
from .sync import Emission
from .thread_events import ThreadEvents


class Feed:
    """Finds the room of an event and hands the event to the class that handles it."""

    def __init__(self, state: ConnectionState, cache: RoomCache) -> None:
        self._cache = cache
        self._actions: dict[str, RoomAction] = {
            **MemberEvents(state).actions,
            **ThreadEvents(state).actions,
            **RoomFeed(state).actions,
        }

    def handles(self, event: GatewayEvent) -> bool:
        return event.name in self._actions

    async def route(self, event: GatewayEvent) -> list[Emission]:
        room = self._cache.rooms.get(read_id(event.payload, "roomId"))
        return await self._actions[event.name](room, event.payload) if room else []
