from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Iterable
from typing import TYPE_CHECKING

from ..errors import HTTPException, NotFound, RateLimited, RequestFailed
from ..http import Route
from ..payload import Payload
from ..user import User

if TYPE_CHECKING:
    from .connection import ConnectionState

_log = logging.getLogger(__name__)

REMEMBERED_USERS = 10_000
CONCURRENT_REQUESTS = 10


class UserStore:
    """Remembers users from messages and loads the ones that are missing."""

    def __init__(self, state: ConnectionState) -> None:
        self._state = state
        self._users: OrderedDict[int, User] = OrderedDict()
        self._slots = asyncio.Semaphore(CONCURRENT_REQUESTS)

    def get(self, user_id: int) -> User | None:
        own = self._state.user
        return own if own is not None and own.id == user_id else self._users.get(user_id)

    def find(self, name: str) -> User | None:
        return next((user for user in self._users.values() if name in (user.name, user.global_name)), None)

    def store(self, data: Payload) -> User:
        user = User(self._state, data)
        self._users[user.id] = user
        self._users.move_to_end(user.id)
        if len(self._users) > REMEMBERED_USERS:
            self._users.popitem(last=False)
        return user

    def store_public(self, data: Payload) -> User:
        """Store a user in the format of interactions, with ``global_name`` and ``bot``."""
        return self.store({**data, "displayName": data.get("global_name"), "isBot": data.get("bot") is True})

    async def fetch(self, user_id: int) -> User:
        body = await self._state.http.request(Route("GET", "/users/{user_id}", user_id=user_id))
        return self.store(body if isinstance(body, dict) else {})

    async def resolve(self, user_ids: Iterable[int]) -> list[User]:
        """Return the users in order. A user that Veiled does not return is left out."""
        users = await asyncio.gather(*(self._get_or_fetch(user_id) for user_id in user_ids))
        return [user for user in users if user]

    async def _get_or_fetch(self, user_id: int) -> User | None:
        async with self._slots:
            if user := self.get(user_id):
                return user
            try:
                return await self.fetch(user_id)
            except NotFound:
                return None
            except (HTTPException, RateLimited, RequestFailed) as error:
                _log.warning("The user %s could not be loaded: %s", user_id, error)
                return None
