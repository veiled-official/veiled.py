from __future__ import annotations

from typing import TYPE_CHECKING

from .color import Color
from .object import Object
from .payload import Payload, read_id, read_int, read_permissions, read_str

if TYPE_CHECKING:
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
        self._default = data.get("isEveryone") is True

    def is_default(self) -> bool:
        """Return whether this is the ``@everyone`` role."""
        return self._default

    @property
    def mention(self) -> str:
        """The text that mentions the role."""
        return "@everyone" if self._default else f"<@&{self.id}>"

    def __str__(self) -> str:
        return self.name
