from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from ..payload import Payload, read_id
from ..raw_events import RawThreadDeleteEvent, RawThreadUpdateEvent
from ..recent import RecentIds
from ..thread import ThreadMember, read_thread
from .member_events import RoomAction
from .sync import Emission

if TYPE_CHECKING:
    from ..room import Room
    from .connection import ConnectionState


class ThreadEvents:
    """Applies thread events to the thread cache."""

    def __init__(self, state: ConnectionState) -> None:
        self._state = state
        self._created = RecentIds()
        self.actions: dict[str, RoomAction] = {
            "THREAD_CREATE": self._create,
            "THREAD_UPDATE": self._update,
            "THREAD_DELETE": self._delete,
            "THREAD_MEMBER_ADD": self._add_member,
            "THREAD_MEMBER_REMOVE": self._remove_member,
        }

    async def _create(self, room: Room, data: Payload) -> list[Emission]:
        if not self._created.add(read_id(data, "threadId")):
            return []
        return [("thread_create", (read_thread(self._state, data, room=room),))]

    async def _update(self, room: Room, data: Payload) -> list[Emission]:
        thread_id = read_id(data, "threadId")
        before = copy.copy(room.get_thread(thread_id))
        thread = read_thread(self._state, data, room=room)
        raw = RawThreadUpdateEvent(thread_id, thread.parent_id, room.id, thread, data)
        emissions: list[Emission] = [("raw_thread_update", (raw,))]
        if before is not None and vars(before) != vars(thread):
            emissions.append(("thread_update", (before, thread)))
        return emissions

    async def _delete(self, room: Room, data: Payload) -> list[Emission]:
        thread_id = read_id(data, "threadId")
        thread = room._threads.pop(thread_id, None)
        raw = RawThreadDeleteEvent(thread_id, read_id(data, "laneId"), room.id, thread)
        emissions: list[Emission] = [("raw_thread_delete", (raw,))]
        return [*emissions, ("thread_delete", (thread,))] if thread else emissions

    async def _add_member(self, room: Room, data: Payload) -> list[Emission]:
        return await self._change_member("thread_member_join", room, data)

    async def _remove_member(self, room: Room, data: Payload) -> list[Emission]:
        return await self._change_member("thread_member_remove", room, data)

    async def _change_member(self, name: str, room: Room, data: Payload) -> list[Emission]:
        """For a public thread, Veiled sends a stored event and a copy without an event ID."""
        if data.get("isPrivate") is False and "gateway_event_id" not in data:
            return []
        thread_id, user_id = read_id(data, "threadId"), read_id(data, "userId")
        thread = room.get_thread(thread_id) or await room.fetch_thread(thread_id)
        member = room.get_member(user_id)
        users = [member] if member else await self._state.users.resolve([user_id])
        return [(name, (ThreadMember(thread, user),)) for user in users]
