from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, cast

from ..http import Route
from ..object import Object

if TYPE_CHECKING:
    from ..room import Room
    from ..state.connection import ConnectionState


class RoomPart(Object):
    """Base class of the groups of methods that make up a :class:`Room`."""

    _state: ConnectionState

    @property
    def _self(self) -> Room:
        return cast("Room", self)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: object = None,
        query: Mapping[str, int | str] | None = None,
        reason: str | None = None,
        **parameters: int | str,
    ) -> object:
        route = Route(method, "/rooms/{room_id}" + path, room_id=self.id, **parameters)
        return await self._state.http.request(route, json=json, query=query, reason=reason)
