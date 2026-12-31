from __future__ import annotations

from typing import TYPE_CHECKING

from ..invite import Invite
from ..lane import Lane
from ..payload import Payload, read_id
from ..scheduled_event import ScheduledEvent
from .member_events import RoomAction
from .sync import Emission

if TYPE_CHECKING:
    from ..room import Room
    from .connection import ConnectionState


class RoomFeed:
    """Turns the events of invites, webhooks and scheduled events into client events."""

    def __init__(self, state: ConnectionState) -> None:
        self._state = state
        self.actions: dict[str, RoomAction] = {
            "INVITE_CREATE": self._create_invite,
            "INVITE_UPDATE": self._update_invite,
            "INVITE_DELETE": self._delete_invite,
            "WEBHOOK_CREATE": self._change_webhooks,
            "WEBHOOK_UPDATE": self._change_webhooks,
            "WEBHOOK_DELETE": self._change_webhooks,
            "SCHEDULED_EVENT_UPDATE": self._change_scheduled_event,
        }

    async def _create_invite(self, room: Room, data: Payload) -> list[Emission]:
        return [("invite_create", (Invite(self._state, data, room),))]

    async def _update_invite(self, room: Room, data: Payload) -> list[Emission]:
        return [("invite_update", (Invite(self._state, data, room),))]

    async def _delete_invite(self, room: Room, data: Payload) -> list[Emission]:
        return [("invite_delete", (Invite(self._state, data, room),))]

    async def _change_webhooks(self, room: Room, data: Payload) -> list[Emission]:
        lane = room.get_lane(read_id(data, "laneId"))
        return [("webhooks_update", (lane,))] if isinstance(lane, Lane) else []

    async def _change_scheduled_event(self, room: Room, data: Payload) -> list[Emission]:
        """Veiled also sends hints without the event. They describe no change, so they are left out."""
        before, after = (
            ScheduledEvent(room, item) if isinstance(item := data.get(key), dict) else None
            for key in ("before", "after")
        )
        action = data.get("action")
        if action == "CREATED" and after:
            return [("scheduled_event_create", (after,))]
        if action in ("UPDATED", "CANCELLED") and before and after:
            return [("scheduled_event_update", (before, after))]
        event = after or before
        if action not in ("RSVP_ADDED", "RSVP_REMOVED") or event is None or "userId" not in data:
            return []
        name = "scheduled_event_user_add" if action == "RSVP_ADDED" else "scheduled_event_user_remove"
        user_id = read_id(data, "userId")
        member = room.get_member(user_id)
        users = [member] if member else await self._state.users.resolve([user_id])
        return [(name, (event, user)) for user in users]
