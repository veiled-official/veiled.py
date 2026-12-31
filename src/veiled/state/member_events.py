from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any, TypeAlias

from ..errors import NotFound
from ..member import Status
from ..payload import Payload, read_id, read_str
from .sync import Emission

if TYPE_CHECKING:
    from ..room import Room
    from .connection import ConnectionState

RoomAction: TypeAlias = Callable[["Room", Payload], Awaitable[list[Emission]]]


class MemberEvents:
    """Applies the events of one member at a time to the member cache.

    The cache holds every member with the ``members`` intent and nobody without it.
    """

    def __init__(self, state: ConnectionState) -> None:
        self._state = state
        self._locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.actions: dict[str, RoomAction] = {
            "MEMBER_JOIN": self._ordered(self._join),
            "MEMBER_LEAVE": self._ordered(self._leave),
            "MEMBER_UPDATE": self._ordered(self._update),
            "MEMBER_ROLE_ADD": self._ordered(self._update),
            "MEMBER_ROLE_REMOVE": self._ordered(self._update),
            "MEMBER_TIMEOUT": self._ordered(self._update),
            "MEMBER_BAN": self._ordered(self._ban),
            "MEMBER_UNBAN": self._ordered(self._unban),
            "PRESENCE_UPDATE": self._ordered(self._change_presence),
        }

    def _ordered(self, action: RoomAction) -> RoomAction:
        async def run(room: Room, data: Payload) -> list[Emission]:
            async with self._locks[room.id]:
                return await action(room, data)

        return run

    async def _join(self, room: Room, data: Payload) -> list[Emission]:
        user_id = read_id(data, "userId")
        if user_id in room._members:
            return []
        try:
            member = await room.fetch_member(user_id)
        except NotFound:
            return []
        room._members[user_id] = member
        return [("member_join", (member,))]

    async def _leave(self, room: Room, data: Payload) -> list[Emission]:
        member = room._members.pop(read_id(data, "userId"), None)
        return [("member_remove", (member,))] if member else []

    async def _update(self, room: Room, data: Payload) -> list[Emission]:
        member = room._members.get(read_id(data, "userId"))
        before = member._change(**_read_changes(data)) if member else None
        return [("member_update", (before, member))] if before else []

    async def _change_presence(self, room: Room, data: Payload) -> list[Emission]:
        member = room._members.get(read_id(data, "userId"))
        status = Status(read_str(data, "status").lower())
        before = member._change(status=status) if member else None
        return [("presence_update", (before, member))] if before else []

    async def _ban(self, room: Room, data: Payload) -> list[Emission]:
        """Veiled sends no ``MEMBER_LEAVE`` after a ban."""
        user_id = read_id(data, "userId")
        member = room._members.pop(user_id, None)
        if member:
            return [("member_ban", (room, member)), ("member_remove", (member,))]
        return [("member_ban", (room, user)) for user in await self._state.users.resolve([user_id])]

    async def _unban(self, room: Room, data: Payload) -> list[Emission]:
        users = await self._state.users.resolve([read_id(data, "userId")])
        return [("member_unban", (room, user)) for user in users]


def _read_changes(data: Payload) -> dict[str, Any]:
    nested = data.get("member")
    member = nested if isinstance(nested, dict) else {}
    changes: dict[str, Any] = {}
    if "nick" in member or "nickname" in data:
        changes["nick"] = member.get("nick", data.get("nickname"))
    roles = member.get("roles", data.get("roleIds"))
    if isinstance(roles, list):
        changes["_role_ids"] = frozenset(int(role_id) for role_id in roles)
    if "timeoutUntil" in data:
        until = data["timeoutUntil"]
        changes["timed_out_until"] = datetime.fromisoformat(until) if until else None
    return changes
