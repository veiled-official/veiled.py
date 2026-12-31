from __future__ import annotations

import copy
from collections.abc import AsyncIterator
from datetime import datetime
from typing import TYPE_CHECKING, NamedTuple

from .errors import UnsupportedFeature
from .http import Route
from .member import read_time
from .messageable import Messageable
from .object import Object
from .payload import Payload, optional_id, read_int, read_object, read_objects, read_str
from .utils import MISSING

if TYPE_CHECKING:
    from .http import HTTPClient
    from .lane import Lane
    from .message import Message
    from .room import Room
    from .state.connection import ConnectionState
    from .user import User

__all__ = ("Thread", "ThreadMember", "ThreadWithMessage")

PAGE_SIZE = 100


class Thread(Messageable, Object):
    """A thread of a text lane, or a post of a forum lane."""

    def __init__(
        self, state: ConnectionState, data: Payload, *, id: int, lane_id: int, room: Room | None
    ) -> None:
        super().__init__(id)
        self._state = state
        self.parent_id = lane_id
        self.room = room
        self.name = ""
        self.owner_id: int | None = None
        self.starter_message_id: int | None = None
        self.archived = False
        self.locked = False
        self.pinned = False
        self.private = False
        self.auto_archive_duration = 1440
        self.slowmode_delay = 0
        self.message_count = 0
        self.member_count = 0
        self._update(data)

    def _update(self, data: Payload) -> None:
        """Read the fields that Veiled sent. A gateway event has fewer fields than an API answer."""
        if "name" in data:
            self.name = read_str(data, "name")
        self.owner_id = optional_id(data, "ownerId") or self.owner_id
        self.starter_message_id = optional_id(data, "starterMessageId") or self.starter_message_id
        for name, key in _SWITCHES.items():
            if key in data:
                setattr(self, name, data[key] is True)
        if "autoArchiveDuration" in data:
            self.auto_archive_duration = read_int(data, "autoArchiveDuration") // 60
        self.slowmode_delay = read_int(data, "slowmode", self.slowmode_delay)
        self.message_count = read_int(data, "messageCount", self.message_count)
        self.member_count = read_int(data, "memberCount", self.member_count)

    @property
    def _lane_id(self) -> int:
        return self.parent_id

    @property
    def _room(self) -> Room | None:
        return self.room

    @property
    def _thread_id(self) -> int:
        return self.id

    @property
    def parent(self) -> Lane | None:
        """The lane that holds the thread."""
        return self.room.get_lane(self.parent_id) if self.room else None

    @property
    def owner(self) -> User | None:
        """The user who started the thread, if the client knows the user."""
        if self.owner_id is None:
            return None
        member = self.room.get_member(self.owner_id) if self.room else None
        return member or self._state.users.get(self.owner_id)

    @property
    def mention(self) -> str:
        """The text that links to the thread."""
        return f"<#{self.id}>"

    def is_private(self) -> bool:
        """Return whether only invited members see the thread."""
        return self.private

    async def edit(
        self,
        *,
        name: str = MISSING,
        auto_archive_duration: int = MISSING,
        slowmode_delay: int = MISSING,
        archived: bool = MISSING,
        locked: bool = MISSING,
        pinned: bool = MISSING,
    ) -> Thread:
        """Edit the thread and return the new version. Each of the last three options needs a request.

        ``auto_archive_duration`` is 60, 1440, 4320 or 10080 minutes. A lane has one pinned thread, so
        ``pinned=True`` unpins the others.
        """
        body: Payload = {}
        if name is not MISSING:
            body["name"] = name
        if auto_archive_duration is not MISSING:
            body["autoArchiveDuration"] = auto_archive_duration * 60
        if slowmode_delay is not MISSING:
            body["slowmode"] = slowmode_delay
        if not body and archived is MISSING and locked is MISSING and pinned is MISSING:
            raise TypeError("Pass at least one option.")
        changed = copy.copy(self)
        if archived is False:
            await changed._change("/unarchive")
        if body:
            changed._update(read_object(await self._request("PATCH", "", json=body), "thread"))
        if locked is not MISSING:
            await changed._change("/lock" if locked else "/unlock")
        if pinned is not MISSING:
            await changed._pin(pinned)
        if archived:
            await changed._change("/archive")
        return changed

    async def delete(self) -> None:
        """Delete the thread. Veiled also deletes its first message and every reply."""
        await self._request("DELETE", "")

    async def join(self) -> None:
        """Add the bot to the thread."""
        await self.add_user(self._me())

    async def leave(self) -> None:
        """Remove the bot from the thread."""
        await self.remove_user(self._me())

    async def add_user(self, user: Object, /) -> None:
        """Add a member of the room to the thread."""
        await self._request("POST", "/members", json={"userId": str(user.id)})

    async def remove_user(self, user: Object, /) -> None:
        """Remove a user from the thread."""
        await self._request("DELETE", "/members/{user_id}", user_id=user.id)

    async def fetch_members(self) -> list[ThreadMember]:
        """Load the members of the thread. Veiled returns at most 200."""
        rows = read_objects(await self._request("GET", "/members"), "members")
        return [ThreadMember(self, self._state.users.store(row), read_time(row, "joinedAt")) for row in rows]

    async def _pin(self, pinned: bool) -> None:
        current = read_object(await self._request("GET", ""), "thread")
        if (current.get("isPinned") is True) is not pinned:
            await self._change("/pin")

    async def _change(self, action: str) -> None:
        self._update(read_object(await self._request("POST", action), "thread"))

    def _me(self) -> Object:
        assert self._state.user is not None
        return self._state.user

    async def _request(self, method: str, path: str, *, json: object = None, **parameters: int) -> object:
        route = Route(method, "/threads/{thread_id}" + path, thread_id=self.id, **parameters)
        return await self._state.http.request(route, json=json)

    def __str__(self) -> str:
        return self.name


_SWITCHES = {
    "archived": "isArchived",
    "locked": "isLocked",
    "pinned": "isPinned",
    "private": "isPrivate",
}


class ThreadMember(Object):
    """A user in a thread. ``joined_at`` is ``None`` in a gateway event."""

    def __init__(self, thread: Thread, user: User, joined_at: datetime | None = None) -> None:
        super().__init__(user.id)
        self.thread = thread
        self.user = user
        self.joined_at = joined_at


class ThreadWithMessage(NamedTuple):
    """A new post of a forum and its first message."""

    thread: Thread
    message: Message


async def start_thread(
    lane: Messageable, *, name: str, message: Object, auto_archive_duration: int | None, private: bool
) -> Thread:
    lane._refuse_in_direct_message("a thread")
    lane._refuse_in_thread("a thread")
    body = {**thread_body(name, auto_archive_duration), "starterMessageId": str(message.id)}
    if private:
        body["isPrivate"] = True
    answer = await lane._state.http.request(lane._route("POST", "/threads"), json=body)
    return read_thread(lane._state, read_object(answer, "thread"), lane_id=lane._lane_id, room=lane._room)


def thread_body(name: str, auto_archive_duration: int | None) -> Payload:
    if auto_archive_duration is None:
        return {"name": name}
    return {"name": name, "autoArchiveDuration": auto_archive_duration * 60}


def read_thread(
    state: ConnectionState, data: Payload, *, lane_id: int | None = None, room: Room | None
) -> Thread:
    """Create a thread, or update the cached one. A gateway event names the thread ``threadId``."""
    thread_id = optional_id(data, "threadId") or int(read_str(data, "id"))
    cached = room._threads.get(thread_id) if room else None
    if cached is not None:
        cached._update(data)
        return cached
    parent_id = lane_id or int(read_str(data, "laneId"))
    thread = Thread(state, data, id=thread_id, lane_id=parent_id, room=room)
    if room is not None:
        room._threads[thread_id] = thread
    return thread


async def read_threads(
    http: HTTPClient, lane_id: int, *, archived: bool, limit: int | None
) -> AsyncIterator[Payload]:
    route = Route("GET", "/lanes/{lane_id}/threads", lane_id=lane_id)
    cursor: int | None = None
    while limit is None or limit > 0:
        size = PAGE_SIZE if limit is None else min(limit, PAGE_SIZE)
        query: dict[str, int | str] = {"archived": "true" if archived else "false", "limit": size}
        if cursor is not None:
            query["cursor"] = cursor
        rows = read_objects(await http.request(route, query=query), "threads")
        for row in rows:
            yield row
        if len(rows) < size:
            return
        cursor = int(read_str(rows[-1], "id"))
        limit = None if limit is None else limit - size


def refuse_empty_thread(message: Object | None) -> Object:
    if message is None:
        raise UnsupportedFeature("Veiled needs a message for a thread. Send a message, then pass it.")
    return message
