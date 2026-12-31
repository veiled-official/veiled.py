from __future__ import annotations

from typing import TYPE_CHECKING

from ..dm import DMLane
from ..http import Route
from ..payload import read_id, read_object

if TYPE_CHECKING:
    from ..user import User
    from .connection import ConnectionState


class DirectMessages:
    """The direct messages that the client knows."""

    def __init__(self, state: ConnectionState) -> None:
        self._state = state
        self._lanes: dict[int, DMLane] = {}

    def find(self, user_id: int) -> DMLane | None:
        lanes = self._lanes.values()
        return next((lane for lane in lanes if lane.recipient and lane.recipient.id == user_id), None)

    def get(self, lane_id: int) -> DMLane | None:
        return self._lanes.get(lane_id)

    def get_or_create(self, lane_id: int, recipient: User | None = None) -> DMLane:
        lane = self._lanes.setdefault(lane_id, DMLane(self._state, lane_id))
        lane.recipient = lane.recipient or recipient
        return lane

    async def open(self, user: User) -> DMLane:
        body = await self._state.http.request(Route("POST", "/dms"), json={"recipientIds": [str(user.id)]})
        return self.get_or_create(read_id(read_object(body, "channel"), "id"), user)
