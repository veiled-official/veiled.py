from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from ..errors import NotFound
from ..http import Route
from ..member import Member, read_member
from ..payload import Payload, optional_str, read_objects
from .base import RoomPart

if TYPE_CHECKING:
    from ..http import HTTPClient

PAGE_SIZE = 500


class RoomMembers(RoomPart):
    """The members of a room."""

    _members: dict[int, Member]

    @property
    def members(self) -> list[Member]:
        """The members of the room. The list is empty without the ``members`` intent."""
        return list(self._members.values())

    @property
    def me(self) -> Member | None:
        """The bot as a member. It needs the ``members`` intent."""
        return self._members.get(self._state.user.id) if self._state.user else None

    @property
    def owner(self) -> Member | None:
        """The owner of the room. It needs the ``members`` intent."""
        return self._members.get(self._self.owner_id)

    def get_member(self, user_id: int, /) -> Member | None:
        """Return a cached member. The cache needs the ``members`` intent."""
        return self._members.get(user_id)

    def get_member_named(self, name: str, /) -> Member | None:
        """Return the cached member with a username, a nickname or a display name."""
        members = self._members.values()
        return next((item for item in members if item.name == name), None) or next(
            (item for item in members if name in (item.nick, item.global_name)), None
        )

    async def fetch_member(self, user_id: int, /) -> Member:
        """Load a member. An unknown ID raises :exc:`NotFound`."""
        async for member in self._read_members(None, {"search": user_id}):
            if member.id == user_id:
                return member
        raise NotFound(404, f"The room has no member {user_id}.")

    async def fetch_members(self, *, limit: int | None = 1000) -> AsyncIterator[Member]:
        """Load the members. ``limit=None`` loads all of them."""
        async for member in self._read_members(limit, {}):
            yield member

    async def query_members(self, query: str, *, limit: int = 5) -> list[Member]:
        """Load the members whose nickname, username or display name contains a text."""
        if not query:
            raise ValueError("query must not be empty.")
        return [member async for member in self._read_members(limit, {"search": query})]

    async def _read_members(self, limit: int | None, filters: dict[str, int | str]) -> AsyncIterator[Member]:
        async for row in read_member_rows(self._state.http, self.id, limit=limit, filters=filters):
            yield read_member(self._self, row)


async def read_member_rows(
    http: HTTPClient, room_id: int, *, limit: int | None = None, filters: dict[str, int | str] | None = None
) -> AsyncIterator[Payload]:
    route = Route("GET", "/rooms/{room_id}/members", room_id=room_id)
    query: dict[str, int | str] = dict(filters or {})
    while limit is None or limit > 0:
        query["limit"] = PAGE_SIZE if limit is None else min(limit, PAGE_SIZE)
        body = await http.request(route, query=query)
        rows = read_objects(body, "members")
        for row in rows[:limit]:
            yield row
        cursor = optional_str(body, "nextCursor") if isinstance(body, dict) else None
        if not rows or cursor is None:
            return
        query["cursor"] = cursor
        limit = None if limit is None else limit - len(rows)
