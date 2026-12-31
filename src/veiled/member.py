from __future__ import annotations

import copy
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING

from .color import Color
from .errors import UnsupportedFeature
from .object import Object
from .payload import Payload, optional_str, read_id, read_object, read_objects
from .permissions import Permissions
from .user import User
from .utils import MISSING

if TYPE_CHECKING:
    from .role import Role
    from .room import Room

__all__ = ("Member", "Status")


class Status(Enum):
    """The online status of a member or of the bot."""

    online = "online"
    idle = "idle"
    dnd = "dnd"
    do_not_disturb = "dnd"
    offline = "offline"
    invisible = "invisible"


class Member(User):
    """A user in a room.

    ``joined_at`` is ``None`` if Veiled did not send it. ``timed_out_until`` needs the ``moderate_members``
    permission. ``status`` stays ``offline`` without the ``presences`` intent.
    """

    def __init__(
        self,
        room: Room,
        user: User,
        *,
        nick: str | None = None,
        role_ids: Sequence[int] = (),
        joined_at: datetime | None = None,
        timed_out_until: datetime | None = None,
    ) -> None:
        self._copy_user(user)
        self.room = room
        self.nick = nick
        self.joined_at = joined_at
        self.timed_out_until = timed_out_until
        self.status = Status.offline
        self._role_ids = frozenset(role_ids)

    def _copy_user(self, user: User) -> None:
        self.id = user.id
        self._state = user._state
        self.name = user.name
        self.global_name = user.global_name
        self.avatar = user.avatar
        self.bot = user.bot

    def _change(self, **values: object) -> Member | None:
        """Set attributes. Return the member before the change, or ``None`` if nothing changed."""
        before = copy.copy(self)
        for name, value in values.items():
            setattr(self, name, value)
        return before if vars(before) != vars(self) else None

    def _changed_copy(self, **values: object) -> Member:
        changed = copy.copy(self)
        changed._change(**values)
        return changed

    @property
    def display_name(self) -> str:
        """The name that Veiled shows for the member in the room."""
        return self.nick or super().display_name

    @property
    def roles(self) -> list[Role]:
        """The roles of the member, lowest first. The first one is ``@everyone``."""
        return [role for role in self.room.roles if role.is_default() or role.id in self._role_ids]

    @property
    def top_role(self) -> Role | None:
        """The highest role of the member."""
        roles = self.roles
        return roles[-1] if roles else None

    @property
    def color(self) -> Color:
        """The color of the highest role that has a color."""
        return next((role.color for role in reversed(self.roles) if role.color.value), Color.default())

    colour = color

    @property
    def room_permissions(self) -> Permissions:
        """The permissions in the whole room. Lane overwrites and a timeout are not part of them."""
        value = 0
        for role in self.roles:
            value |= role.permissions.value
        granted = Permissions(value)
        return Permissions.all() if self.id == self.room.owner_id or granted.administrator else granted

    def get_role(self, role_id: int, /) -> Role | None:
        """Return a role if the member has it."""
        return next((role for role in self.roles if role.id == role_id), None)

    def is_timed_out(self) -> bool:
        """Return whether a timeout is active."""
        return self.timed_out_until is not None and self.timed_out_until > datetime.now(UTC)

    async def edit(
        self,
        *,
        nick: str | None = MISSING,
        roles: Sequence[Object] = MISSING,
        timed_out_until: datetime | None = MISSING,
        reason: str | None = None,
    ) -> Member:
        """Edit the member and return the new version. ``roles`` is the complete new list."""
        changes: dict[str, object] = {}
        body: Payload = {}
        if nick is not MISSING:
            body["nickname"] = changes["nick"] = nick or None
        if roles is not MISSING:
            default = self.room.default_role
            role_ids = [role.id for role in roles if default is None or role.id != default.id]
            body["roleIds"] = [str(role_id) for role_id in role_ids]
            changes["_role_ids"] = frozenset(role_ids)
        if not body and timed_out_until is MISSING:
            raise TypeError("Pass nick, roles or timed_out_until.")
        if body:
            await self.room._request(
                "PATCH", "/members/{user_id}/nickname", json=_with_reason(body, reason), user_id=self.id
            )
        if timed_out_until is not MISSING:
            await self.timeout(timed_out_until, reason=None if timed_out_until is None else reason)
            changes["timed_out_until"] = timed_out_until
        return self._changed_copy(**changes)

    async def timeout(self, until: timedelta | datetime | None, /, *, reason: str | None = None) -> None:
        """Stop the member from writing and speaking for 1 minute to 28 days. ``None`` ends the timeout."""
        if until is None:
            if reason is not None:
                raise UnsupportedFeature("Veiled takes no reason for the end of a timeout.")
            await self.room._request("DELETE", "/timeouts/{user_id}", user_id=self.id)
            return
        if isinstance(until, datetime):
            if until.tzinfo is None:
                raise TypeError("until must be a datetime with a time zone.")
            until = until - datetime.now(UTC)
        body = {"userId": str(self.id), "duration": round(until.total_seconds())}
        await self.room._request("POST", "/timeouts", json=_with_reason(body, reason))

    async def add_roles(self, *roles: Object, reason: str | None = None) -> None:
        """Give roles to the member, with one request for each role."""
        for role in roles:
            await self.room._request(
                "PUT",
                "/members/{user_id}/roles/{role_id}",
                json=_with_reason({}, reason),
                user_id=self.id,
                role_id=role.id,
            )

    async def remove_roles(self, *roles: Object, reason: str | None = None) -> None:
        """Take roles from the member, with one request for each role."""
        for role in roles:
            await self.room._request(
                "DELETE",
                "/members/{user_id}/roles/{role_id}",
                json=_with_reason({}, reason),
                user_id=self.id,
                role_id=role.id,
            )

    async def kick(self, *, reason: str | None = None) -> None:
        """Remove the member from the room."""
        await self.room.kick(self, reason=reason)

    async def ban(self, *, reason: str | None = None, delete_message_days: int = 0) -> None:
        """Ban the member from the room."""
        await self.room.ban(self, reason=reason, delete_message_days=delete_message_days)

    async def unban(self) -> None:
        """Remove the ban of the member."""
        await self.room.unban(self)

    def __repr__(self) -> str:
        return f"<Member id={self.id} name={self.name!r} nick={self.nick!r} room={self.room!r}>"


def read_member(room: Room, data: Payload) -> Member:
    """Read a row of the member list."""
    return Member(
        room,
        room._state.users.store(read_object(data, "User")),
        nick=optional_str(data, "nickname"),
        role_ids=[read_id(row, "roleId") for row in read_objects(data, "roles")],
        joined_at=read_time(data, "joinedAt"),
        timed_out_until=read_time(data, "timeoutUntil"),
    )


def read_time(data: Payload, key: str) -> datetime | None:
    value = optional_str(data, key)
    return datetime.fromisoformat(value) if value else None


def _with_reason(body: Payload, reason: str | None) -> Payload:
    return body if reason is None else {**body, "reason": reason}
