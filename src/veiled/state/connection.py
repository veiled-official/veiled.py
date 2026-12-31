from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from ..errors import VeiledException
from ..mentions import AllowedMentions
from ..message import Message, PartialMessage
from ..messageable import Messageable, PartialMessageable
from ..payload import Payload, read_object, read_str, read_thread_id
from ..user import User
from .messages import MessageCache
from .users import UserStore
from .views import ViewStore

if TYPE_CHECKING:
    from ..http import HTTPClient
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
        self.messages = MessageCache(max_messages)
        self.views = ViewStore()
        self._warned_about_mentions = False
        self._scheduled: set[asyncio.Task[None]] = set()

    def create_partial_message(self, lane: Messageable, message_id: int) -> PartialMessage:
        return PartialMessage(state=self, lane=lane, id=message_id)

    async def create_message(self, lane: Messageable, data: Payload) -> Message:
        author = await self._read_author(data)
        message = Message(state=self, lane=self._place(lane, data), data=data, author=author)
        message.mentions = await self.users.resolve(message.raw_mentions)
        return message

    async def update_message(self, message: Message, data: Payload) -> None:
        message._update(data)
        message.mentions = await self.users.resolve(message.raw_mentions)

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
        """Say once that the default limits do not apply to answers of interactions."""
        if self.allowed_mentions is not None and not self._warned_about_mentions:
            self._warned_about_mentions = True
            _log.warning(
                "Veiled has no allowed_mentions for answers to interactions. The default of the client does "
                "not limit the mentions in them."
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

    def _place(self, lane: Messageable, data: Payload) -> Messageable:
        thread_id = read_thread_id(data)
        if thread_id is None or thread_id == lane._thread_id:
            return lane
        return PartialMessageable(self, lane_id=lane._lane_id, thread_id=thread_id, room=lane._room)

    async def _read_author(self, data: Payload) -> User:
        author = read_object(data, "author")
        if author.get("isWebhook") is True:
            return User(self, {**author, "id": read_str(author, "id").rpartition(":")[2]})
        if "isBot" in author:
            return self.users.store(author)
        known = await self.users.resolve([int(read_str(author, "id"))])
        return known[0] if known else User(self, author)
