from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .asset import Asset, read_asset
from .object import Object
from .payload import Payload, optional_str, read_id, read_str

if TYPE_CHECKING:
    from .dm import DMLane
    from .message import Message
    from .state.connection import ConnectionState

__all__ = ("ClientUser", "User")


class User(Object):
    """A Veiled user."""

    def __init__(self, state: ConnectionState, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self._state = state
        self.name = read_str(data, "username")
        self.global_name = optional_str(data, "displayName")
        self.avatar: Asset | None = read_asset(state, data, "avatar")
        self.bot = data.get("isBot") is True

    @property
    def display_name(self) -> str:
        """The name that Veiled shows for the user."""
        return self.global_name or self.name

    @property
    def mention(self) -> str:
        """The text that mentions the user."""
        return f"<@{self.id}>"

    @property
    def dm_lane(self) -> DMLane | None:
        """The direct message with the user, if the client knows it."""
        return self._state.direct_messages.find(self.id)

    async def create_dm(self) -> DMLane:
        """Open the direct message with the user."""
        return self.dm_lane or await self._state.direct_messages.open(self)

    async def send(self, content: object = None, **options: Any) -> Message:
        """Send a direct message. The options are those of :meth:`Messageable.send`."""
        return await (await self.create_dm()).send(content, **options)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, User) and other.id == self.id

    __hash__ = Object.__hash__

    def __str__(self) -> str:
        return self.name


class ClientUser(User):
    """The user of the logged-in bot."""
