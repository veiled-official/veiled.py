from __future__ import annotations

from collections.abc import AsyncIterator

from ..ban import BanEntry, read_ban
from ..object import Object
from ..payload import read_objects
from .base import RoomPart

PAGE_SIZE = 100


class RoomModeration(RoomPart):
    """Kicks and bans."""

    async def kick(self, user: Object, *, reason: str | None = None) -> None:
        """Remove a member from the room."""
        body = {} if reason is None else {"reason": reason}
        await self._request("DELETE", "/members/{user_id}", json=body, user_id=user.id)

    async def ban(self, user: Object, *, reason: str | None = None, delete_message_days: int = 0) -> None:
        """Ban a user. ``delete_message_days`` also deletes the messages of the last 0 to 7 days."""
        if not 0 <= delete_message_days <= 7:
            raise ValueError("delete_message_days must be between 0 and 7.")
        body: dict[str, object] = {"deleteMessageDays": delete_message_days}
        if reason is not None:
            body["reason"] = reason
        await self._request("PUT", "/bans/{user_id}", json=body, user_id=user.id)

    async def unban(self, user: Object) -> None:
        """Remove the ban of a user. Veiled takes no reason here."""
        await self._request("DELETE", "/bans/{user_id}", user_id=user.id)

    async def bans(
        self, *, limit: int | None = 1000, before: Object | None = None
    ) -> AsyncIterator[BanEntry]:
        """Load the bans, newest first. ``before`` takes the user of the last ban that you have."""
        cursor = before.id if before else None
        while limit is None or limit > 0:
            size = PAGE_SIZE if limit is None else min(limit, PAGE_SIZE)
            query = {"limit": size} if cursor is None else {"limit": size, "before": cursor}
            rows = read_objects(await self._request("GET", "/bans", query=query), "bans")
            for row in rows:
                entry = read_ban(self._state, row)
                cursor = entry.user.id
                yield entry
            if len(rows) < size:
                return
            limit = None if limit is None else limit - size
