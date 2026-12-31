from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from ..errors import HTTPException, RateLimited, RequestFailed, VeiledException
from ..mentions import AllowedMentions
from ..message import Message, PartialMessage
from ..messageable import Messageable, PartialMessageable
from ..payload import Payload, optional_id, read_str, read_thread_id
from ..thread import Thread
from ..user import User
from .direct_messages import DirectMessages
from .messages import MessageCache
from .users import UserStore
from .views import ViewStore

if TYPE_CHECKING:
    from ..http import HTTPClient
    from ..room import Room
    from ..user import ClientUser

_log = logging.getLogger(__name__)


class ConnectionState:
    """What the objects of one client share. It creates messages from Veiled data."""

    def __init__(
        self, http: HTTPClient, *, max_messages: int, allowed_mentions: AllowedMentions | None
    ) -> None:
        self.http = http
        self.allowed_mentions = allowed_mentions
        self.user: ClientUser | None = None
        self.users = UserStore(self)
        self.direct_messages = DirectMessages(self)
        self.messages = MessageCache(max_messages)
        self.views = ViewStore()
        self._warned_about_mentions = False
        self._scheduled: set[asyncio.Task[None]] = set()

    def create_partial_message(self, lane: Messageable, message_id: int) -> PartialMessage:
        return PartialMessage(state=self, lane=lane, id=message_id)

    async def create_message(self, lane: Messageable, data: Payload) -> Message:
        author = await self._read_author(lane._room, data)
        message = Message(state=self, lane=await self._place(lane, data), data=data, author=author)
        message.mentions = await self.resolve_users(lane._room, message.raw_mentions)
        return message

    async def update_message(self, message: Message, data: Payload) -> None:
        message._update(data)
        message.mentions = await self.resolve_users(message.room, message.raw_mentions)

    async def resolve_users(self, room: Room | None, user_ids: list[int]) -> list[User]:
        """Return the users in order. A cached member of the room replaces its user."""
        cached = room._members if room else {}
        loaded = await self.users.resolve(user_id for user_id in user_ids if user_id not in cached)
        users: dict[int, User] = {user.id: user for user in loaded}
        return [user for user_id in user_ids if (user := cached.get(user_id) or users.get(user_id))]

    def resolve_mentions(
        self, given: AllowedMentions | None, mention_author: bool | None
    ) -> AllowedMentions | None:
        mentions = self.allowed_mentions
        if given is not None:
            mentions = mentions.merge(given) if mentions else given
        if mention_author is not None:
            mentions = (mentions or AllowedMentions()).merge(AllowedMentions(replied_user=mention_author))
        return mentions

    def warn_about_mentions(self) -> None:
        """Say once that some messages ignore the default limits."""
        if self.allowed_mentions is not None and not self._warned_about_mentions:
            self._warned_about_mentions = True
            _log.warning(
                "Veiled has no allowed_mentions for answers to interactions, direct messages and webhooks. "
                "The default of the client does not limit the mentions in them."
            )

    def schedule(self, delay: float, action: Callable[[], Awaitable[None]]) -> None:
        task = asyncio.create_task(self._run_later(delay, action))
        self._scheduled.add(task)
        task.add_done_callback(self._scheduled.discard)

    async def close(self) -> None:
        self.views.close()
        for task in self._scheduled:
            task.cancel()
        if self._scheduled:
            await asyncio.wait(self._scheduled)

    async def _run_later(self, delay: float, action: Callable[[], Awaitable[None]]) -> None:
        await asyncio.sleep(delay)
        try:
            await action()
        except VeiledException as error:
            _log.warning("A scheduled deletion failed: %s", error)

    async def _place(self, lane: Messageable, data: Payload) -> Messageable:
        thread_id = read_thread_id(data)
        if thread_id is None or thread_id == lane._thread_id:
            return lane
        room = lane._room
        return (await self._find_thread(room, thread_id) if room else None) or PartialMessageable(
            self, lane_id=lane._lane_id, thread_id=thread_id, room=room
        )

    async def _find_thread(self, room: Room, thread_id: int) -> Thread | None:
        try:
            return room.get_thread(thread_id) or await room.fetch_thread(thread_id)
        except (HTTPException, RateLimited, RequestFailed) as error:
            _log.warning("The thread %s could not be loaded: %s", thread_id, error)
            return None

    async def _read_author(self, room: Room | None, data: Payload) -> User:
        """An edited direct message names its author only as ``authorId``, or not at all."""
        author = data.get("author")
        if not isinstance(author, dict):
            author = {"id": data.get("authorId") or "0", "username": "Deleted User"}
        if author.get("isWebhook") is True:
            return User(self, {**author, "id": read_str(author, "id").rpartition(":")[2]})
        if "isBot" in author:
            self.users.store(author)
        author_id = optional_id(author, "id") or 0
        known = await self.resolve_users(room, [author_id]) if author_id else []
        return known[0] if known else User(self, author)
