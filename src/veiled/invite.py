from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from .asset import read_asset
from .http import Route
from .member import read_time
from .object import Object
from .payload import Payload, optional_id, optional_int, optional_str, read_id, read_int, read_str
from .user import User

if TYPE_CHECKING:
    from .lane import Lane
    from .room import Room
    from .state.connection import ConnectionState

__all__ = ("Invite", "PartialInviteRoom")

SITE = "https://veiled.lol"


class PartialInviteRoom(Object):
    """The public details of a room that the bot may not be in."""

    def __init__(self, state: ConnectionState, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self.name = read_str(data, "name")
        self.description = optional_str(data, "description")
        self.icon = read_asset(state, data, "icon")
        self.banner = read_asset(state, data, "banner")


class Invite:
    """An invite to a room.

    ``max_age`` is in seconds. The value 0 of ``max_age`` and ``max_uses`` means no limit. An invite from
    :meth:`Client.fetch_invite` is a preview without its limits, inviter and roles. They are ``None`` there.
    """

    def __init__(self, state: ConnectionState, data: Payload, room: Room | None) -> None:
        self._state = state
        self.code = read_str(data, "code")
        nested = data.get("Room")
        details = nested if isinstance(nested, dict) else {}
        self.room: Room | PartialInviteRoom | None = room or (
            PartialInviteRoom(state, details) if details.get("id") else None
        )
        self.lane_id = optional_id(data, "laneId")
        self.inviter_id = optional_id(data, "inviterId")
        self.inviter = self._read_inviter(data)
        self.max_age = read_int(data, "maxAge") if "maxAge" in data else None
        self.max_uses = read_int(data, "maxUses") if "maxUses" in data else None
        self.uses = optional_int(data, "uses")
        self.temporary = data["temporary"] is True if "temporary" in data else None
        roles = data.get("roleIds")
        self.role_ids = [int(role_id) for role_id in roles] if isinstance(roles, list) else None
        self.created_at = read_time(data, "createdAt")
        self.expires_at = read_time(data, "expiresAt")

    def _read_inviter(self, data: Payload) -> User | None:
        inviter = data.get("inviter")
        if self.inviter_id is None:
            return None
        if known := self._state.users.get(self.inviter_id):
            return known
        return (
            User(self._state, {**inviter, "id": str(self.inviter_id)}) if isinstance(inviter, dict) else None
        )

    @property
    def lane(self) -> Lane | None:
        """The lane that the invite opens, if it is in the cache."""
        room = self.room
        if self.lane_id is None or room is None or isinstance(room, PartialInviteRoom):
            return None
        return room.get_lane(self.lane_id)

    @property
    def url(self) -> str:
        """The address of the invite."""
        return f"{SITE}/{self.code}"

    async def delete(self) -> None:
        """Delete the invite."""
        await self._state.http.request(Route("DELETE", "/invites/{code}", code=self.code))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Invite) and other.code == self.code

    def __hash__(self) -> int:
        return hash(self.code)

    def __str__(self) -> str:
        return self.url

    def __repr__(self) -> str:
        return f"<Invite code={self.code!r} room={self.room!r}>"


def invite_body(max_age: int, max_uses: int, *, temporary: bool, roles: Sequence[Object]) -> Payload:
    body: Payload = {"maxAge": max_age, "maxUses": max_uses, "temporary": temporary}
    if roles:
        body["roleIds"] = [str(role.id) for role in roles]
    return body
