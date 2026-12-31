from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .color import Color
from .http import Route
from .object import Object
from .payload import Payload, optional_str, read_id, read_int, read_object, read_permissions, read_str
from .role_options import role_body
from .utils import MISSING

if TYPE_CHECKING:
    from .member import Member
    from .room import Room

__all__ = ("Role",)


class Role(Object):
    """A role in a room."""

    def __init__(self, room: Room, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self.room = room
        self._update(data)

    def _update(self, data: Payload) -> None:
        self.name = read_str(data, "name")
        self.color = Color(read_int(data, "color") & 0xFFFFFF)
        self.position = read_int(data, "position")
        self.permissions = read_permissions(data, "permissions")
        self.managed = data.get("isManaged") is True
        self.mentionable = data.get("isMentionable") is True
        self.hoist = data.get("hoist") is True
        self.display_icon = optional_str(data, "unicodeEmoji")
        self._default = data.get("isEveryone") is True

    def is_default(self) -> bool:
        """Return whether this is the ``@everyone`` role."""
        return self._default

    @property
    def mention(self) -> str:
        """The text that mentions the role."""
        return "@everyone" if self._default else f"<@&{self.id}>"

    @property
    def members(self) -> list[Member]:
        """The cached members with the role. The cache needs the ``members`` intent."""
        return [member for member in self.room.members if self in member.roles]

    async def edit(self, *, position: int = MISSING, reason: str | None = None, **options: Any) -> Role:
        """Edit the role and return the new version.

        The options are ``name``, ``permissions``, ``color``, ``hoist``, ``mentionable``, ``display_icon`` and
        ``position``. ``color=0`` removes the color. ``display_icon`` is a Unicode emoji.
        """
        body = role_body(**options)
        if position is not MISSING:
            body["position"] = position
        if not body:
            raise TypeError("Pass at least one option.")
        return Role(self.room, read_object(await self._request("PATCH", body, reason), "role"))

    async def delete(self, *, reason: str | None = None) -> None:
        """Delete the role."""
        await self._request("DELETE", None, reason)

    async def _request(self, method: str, body: object, reason: str | None) -> object:
        route = Route(method, "/roles/{role_id}", role_id=self.id)
        return await self.room._state.http.request(route, json=body, reason=reason)

    def __str__(self) -> str:
        return self.name
