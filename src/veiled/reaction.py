from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from .emoji import PartialEmoji
from .http import Route
from .object import Object
from .payload import read_id, read_objects

if TYPE_CHECKING:
    from .message import Message
    from .user import User

__all__ = ("Reaction",)

PAGE_SIZE = 100


class Reaction:
    """An emoji under a message and the users who chose it. ``emoji`` is a ``str`` for a Unicode emoji."""

    def __init__(self, message: Message, emoji: PartialEmoji, user_ids: set[int]) -> None:
        self.message = message
        self.emoji: PartialEmoji | str = emoji if emoji.is_custom_emoji() else emoji.name
        self._user_ids = user_ids

    @property
    def count(self) -> int:
        """The number of users who chose the emoji."""
        return len(self._user_ids)

    @property
    def me(self) -> bool:
        """Whether the bot chose the emoji."""
        user = self.message._state.user
        return user is not None and user.id in self._user_ids

    def is_custom_emoji(self) -> bool:
        """Return whether this is an emoji of a room."""
        return isinstance(self.emoji, PartialEmoji)

    async def remove(self, user: Object) -> None:
        """Remove the reaction of one user."""
        await self.message.remove_reaction(self.emoji, user)

    async def clear(self) -> None:
        """Remove this emoji from the message."""
        await self.message.clear_reaction(self.emoji)

    async def users(self, *, limit: int | None = None, after: Object | None = None) -> AsyncIterator[User]:
        """Iterate over the users who chose the emoji, in order of their IDs."""
        state = self.message._state
        if self.message.lane._direct:
            async for user in self._users_of_direct_message(limit, after):
                yield user
            return
        route = Route(
            "GET",
            "/messages/{message_id}/reactions/{emoji}",
            message_id=self.message.id,
            emoji=str(self.emoji),
        )
        cursor = after.id if after else None
        while limit is None or limit > 0:
            size = PAGE_SIZE if limit is None else min(limit, PAGE_SIZE)
            query = {"limit": size} if cursor is None else {"limit": size, "after": cursor}
            rows = read_objects(await state.http.request(route, query=query), "reactions")
            user_ids = [read_id(row, "userId") for row in rows]
            for user in await state.users.resolve(user_ids):
                yield user
            if len(rows) < size:
                return
            cursor = user_ids[-1]
            limit = None if limit is None else limit - size

    async def _users_of_direct_message(self, limit: int | None, after: Object | None) -> AsyncIterator[User]:
        rows = read_objects(await self.message._request("GET", "/reactions"), "reactions")
        chosen = {read_id(row, "userId") for row in rows if row.get("emoji") == str(self.emoji)}
        user_ids = sorted(user_id for user_id in chosen if after is None or user_id > after.id)
        for user in await self.message._state.users.resolve(user_ids[:limit]):
            yield user

    def __str__(self) -> str:
        return str(self.emoji)

    def __repr__(self) -> str:
        return f"<Reaction emoji={self.emoji!r} count={self.count}>"
