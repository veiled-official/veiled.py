from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from typing import TYPE_CHECKING

from .errors import ClientException, IncompleteUpload, NotFound, UnsupportedFeature
from .history import HistoryQuery, HistoryReader, ThreadHistoryReader
from .http import Route
from .mentions import AllowedMentions
from .object import Object
from .outgoing import message_body, one_or_many, read_sent
from .payload import read_id, read_objects, read_str
from .typing_indicator import Typing

if TYPE_CHECKING:
    from .embed import Embed
    from .file import File
    from .message import Message, MessageReference, PartialMessage
    from .room import Room
    from .state.connection import ConnectionState
    from .ui.view import MessageView

__all__ = ("Messageable", "PartialMessageable")

BULK_DELETE_LIMIT = 100
PINS_PAGE_SIZE = 50


class Messageable:
    """Base class of every place that can hold messages."""

    _state: ConnectionState

    @property
    def _lane_id(self) -> int:
        raise NotImplementedError

    @property
    def _room(self) -> Room | None:
        raise NotImplementedError

    @property
    def _thread_id(self) -> int | None:
        return None

    @property
    def _direct(self) -> bool:
        return False

    @property
    def _target(self) -> Messageable:
        """The place that owns the messages. The context of a command sends to its lane."""
        return self

    async def send(
        self,
        content: object = None,
        *,
        embed: Embed | None = None,
        embeds: Sequence[Embed] | None = None,
        file: File | None = None,
        files: Sequence[File] | None = None,
        delete_after: float | None = None,
        allowed_mentions: AllowedMentions | None = None,
        reference: Message | PartialMessage | MessageReference | None = None,
        mention_author: bool | None = None,
        view: MessageView | None = None,
    ) -> Message:
        """Send a message.

        ``reference`` makes the message a reply. ``mention_author`` decides whether the reply notifies the
        author. ``delete_after`` deletes the message after that many seconds. If Veiled publishes the message
        without some of its files, this method raises :exc:`IncompleteUpload`. ``view`` adds buttons, menus
        or a layout.
        """
        if self._direct and (allowed_mentions is not None or mention_author is not None):
            raise UnsupportedFeature("Veiled has no allowed_mentions and mention_author in direct messages.")
        all_embeds, all_files = one_or_many("embed", embed, embeds), one_or_many("file", file, files)
        body = await message_body(self._state.http, content, all_embeds, all_files, view)
        if mentions := self._resolve_mentions(allowed_mentions, mention_author):
            body["allowed_mentions"] = mentions.to_dict()
        if reference is not None:
            body["replyToId"] = str(_message_id(reference))
        if self._thread_id is not None:
            body["threadId"] = str(self._thread_id)
        route = self._route("POST", "/messages")
        data, failures = read_sent(await self._state.http.request(route, json=body))
        message = await self._state.create_message(self._target, data)
        self._state.views.watch(view, message.id)
        if delete_after is not None:
            await message.delete(delay=delete_after)
        if failures:
            raise IncompleteUpload(message, failures)
        return message

    def typing(self) -> Typing:
        """Show that the bot types. Use it with ``async with``, or await it for one short indicator."""
        self._refuse_in_thread("typing")
        self._refuse_in_direct_message("typing")
        return Typing(self._state.http, self._lane_id)

    def get_partial_message(self, message_id: int, /) -> PartialMessage:
        """Return an object that can edit, delete or react to a message without loading it."""
        return self._state.create_partial_message(self._target, message_id)

    async def fetch_message(self, id: int, /) -> Message:
        """Load one message. An unknown ID raises :exc:`NotFound`."""
        route = self._route("GET", "/messages")
        body = await self._state.http.request(route, query={"around": id, "limit": 1})
        for data in read_objects(body, "messages"):
            if read_id(data, "id") == id:
                return await self._state.create_message(self._target, data)
        raise NotFound(404, f"Veiled did not return the message {id}.")

    async def history(
        self,
        *,
        limit: int | None = 100,
        before: Object | None = None,
        after: Object | None = None,
        around: Object | None = None,
        oldest_first: bool | None = None,
    ) -> AsyncIterator[Message]:
        """Iterate over the messages of the lane, newest first, or oldest first with ``after``.

        ``before``, ``after`` and ``around`` take a message that still exists. Messages in threads are left
        out. ``limit=None`` reads everything. A thread has no ``around``, and Veiled sends its oldest
        messages first. Without ``after`` or ``oldest_first=True``, this method reads the whole thread.
        """
        query = HistoryQuery(limit, before, after, around, oldest_first)
        async for data in self._history_reader(query).read():
            yield await self._state.create_message(self._target, data)

    async def pins(self, *, limit: int | None = 50) -> AsyncIterator[Message]:
        """Iterate over the pinned messages, latest pin first."""
        self._refuse_in_thread("pins")
        route = self._route("GET", "/pins")
        before: str | None = None
        while limit is None or limit > 0:
            size = PINS_PAGE_SIZE if limit is None else min(limit, PINS_PAGE_SIZE)
            query: dict[str, int | str] = (
                {"limit": size} if before is None else {"limit": size, "before": before}
            )
            body = await self._state.http.request(route, query=query)
            rows = read_objects(body, "messages")
            for data in rows:
                yield await self._state.create_message(self._target, data)
            if not rows or not isinstance(body, dict) or body.get("hasMore") is not True:
                return
            before = read_str(rows[-1], "pinnedAt")
            limit = None if limit is None else limit - len(rows)

    async def delete_messages(self, messages: Iterable[Object]) -> None:
        """Delete up to 100 messages with one request."""
        self._refuse_in_direct_message("delete_messages")
        ids = list(dict.fromkeys(str(message.id) for message in messages))
        if len(ids) > BULK_DELETE_LIMIT:
            raise ClientException(f"Pass at most {BULK_DELETE_LIMIT} messages.")
        if ids:
            route = self._route("DELETE", "/messages/bulk")
            await self._state.http.request(route, json={"messageIds": ids})

    async def purge(
        self,
        *,
        limit: int | None = 100,
        check: Callable[[Message], bool] | None = None,
        before: Object | None = None,
        after: Object | None = None,
        around: Object | None = None,
        oldest_first: bool | None = None,
    ) -> list[Message]:
        """Delete the messages that pass ``check`` and return them. ``limit`` counts the searched messages."""
        self._refuse_in_direct_message("purge")
        found = [
            message
            async for message in self.history(
                limit=limit, before=before, after=after, around=around, oldest_first=oldest_first
            )
            if check is None or check(message)
        ]
        for start in range(0, len(found), BULK_DELETE_LIMIT):
            await self.delete_messages(found[start : start + BULK_DELETE_LIMIT])
        return found

    def _route(self, method: str, path: str) -> Route:
        base = "/dms/{lane_id}" if self._direct else "/lanes/{lane_id}"
        return Route(method, base + path, lane_id=self._lane_id)

    def _history_reader(self, query: HistoryQuery) -> HistoryReader | ThreadHistoryReader:
        if self._thread_id is not None:
            return ThreadHistoryReader(self._state.http, self._thread_id, query)
        return HistoryReader(self._state.http, self._route("GET", "/messages"), query, direct=self._direct)

    def _resolve_mentions(
        self, given: AllowedMentions | None, mention_author: bool | None
    ) -> AllowedMentions | None:
        if self._direct:
            self._state.warn_about_mentions()
            return None
        return self._state.resolve_mentions(given, mention_author)

    def _refuse_in_thread(self, name: str) -> None:
        if self._thread_id is not None:
            raise UnsupportedFeature(f"This version of veiled.py does not support {name} in a thread.")

    def _refuse_in_direct_message(self, name: str) -> None:
        if self._direct:
            raise UnsupportedFeature(f"Veiled does not support {name} in a direct message.")


class PartialMessageable(Messageable, Object):
    """A thread, or a lane that is not in the cache. ``id`` is the ID of the thread or of the lane."""

    def __init__(
        self, state: ConnectionState, *, lane_id: int, thread_id: int | None = None, room: Room | None = None
    ) -> None:
        super().__init__(thread_id or lane_id)
        self._state = state
        self.lane_id = lane_id
        self.thread_id = thread_id
        self.room = room

    @property
    def _lane_id(self) -> int:
        return self.lane_id

    @property
    def _room(self) -> Room | None:
        return self.room

    @property
    def _thread_id(self) -> int | None:
        return self.thread_id

    @property
    def mention(self) -> str:
        """The text that links to the thread or the lane."""
        return f"<#{self.id}>"


def _message_id(reference: Message | PartialMessage | MessageReference) -> int:
    message_id = getattr(reference, "message_id", None) or getattr(reference, "id", None)
    if not isinstance(message_id, int):
        raise TypeError("reference must be a Message, a PartialMessage or a MessageReference.")
    return message_id
