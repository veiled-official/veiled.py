from __future__ import annotations

import copy
from collections.abc import Callable, Coroutine
from typing import Any, TypeAlias

from ..messageable import Messageable
from ..payload import Payload, read_id
from ..raw_events import RawBulkMessageDeleteEvent, RawMessageDeleteEvent, RawMessageUpdateEvent
from ..recent import RecentIds
from .connection import ConnectionState
from .sync import Emission

LaneAction: TypeAlias = Callable[[Messageable, Payload], Coroutine[Any, Any, list[Emission]]]


class MessageEvents:
    """Turns message events into client events. Veiled can send an edit or a deletion twice."""

    def __init__(self, state: ConnectionState) -> None:
        self._state = state
        self._created = RecentIds()
        self._deleted = RecentIds()
        self.actions: dict[str, LaneAction] = {
            "MESSAGE_CREATE": self._create,
            "MESSAGE_UPDATE": self._update,
            "MESSAGE_DELETE": self._delete,
        }

    async def _create(self, lane: Messageable, data: Payload) -> list[Emission]:
        message_id = read_id(data, "id")
        if message_id in self._deleted or message_id in self._created:
            return []
        message = await self._state.create_message(lane, data)
        self._created.add(message_id)
        self._state.messages.add(message)
        return [("message", (message,))]

    async def _update(self, lane: Messageable, data: Payload) -> list[Emission]:
        message_id = read_id(data, "id")
        if message_id in self._deleted:
            return []
        message = self._state.messages.get(message_id)
        before = copy.copy(message)
        if message is None:
            message = await self._state.create_message(lane, data)
        else:
            await self._state.update_message(message, data)
        raw = RawMessageUpdateEvent(message_id, lane._lane_id, room_id_of(lane), message, before, data)
        emissions: list[Emission] = [("raw_message_edit", (raw,))]
        if before is not None and before._visible_state() != message._visible_state():
            emissions.append(("message_edit", (before, message)))
        return emissions

    async def _delete(self, lane: Messageable, data: Payload) -> list[Emission]:
        listed = data.get("messageIds")
        bulk = isinstance(listed, list)
        rows = [{"messageId": item} for item in listed] if isinstance(listed, list) else [data]
        new = [message_id for row in rows if self._deleted.add(message_id := read_id(row, "messageId"))]
        if not new:
            return []
        cached = [message for message_id in new if (message := self._state.messages.pop(message_id))]
        if bulk:
            raw = RawBulkMessageDeleteEvent(set(new), lane._lane_id, room_id_of(lane), cached)
            found: list[Emission] = [("bulk_message_delete", (cached,))] if cached else []
            return [("raw_bulk_message_delete", (raw,)), *found]
        message = cached[0] if cached else None
        single = RawMessageDeleteEvent(new[0], lane._lane_id, room_id_of(lane), message)
        return [("raw_message_delete", (single,)), *([("message_delete", (message,))] if message else [])]


def room_id_of(lane: Messageable) -> int | None:
    return lane._room.id if lane._room else None
