from __future__ import annotations

from typing import TYPE_CHECKING

from .messageable import Messageable
from .object import Object

if TYPE_CHECKING:
    from .room import Room
    from .state.connection import ConnectionState
    from .user import User

__all__ = ("DMLane",)


class DMLane(Messageable, Object):
    """A direct message. ``recipient`` is the other user, or ``None`` if Veiled did not name the user yet."""

    def __init__(self, state: ConnectionState, id: int, recipient: User | None = None) -> None:
        super().__init__(id)
        self._state = state
        self.recipient = recipient

    @property
    def _lane_id(self) -> int:
        return self.id

    @property
    def _room(self) -> Room | None:
        return None

    @property
    def _direct(self) -> bool:
        return True

    def __str__(self) -> str:
        return f"Direct Message with {self.recipient or 'an unknown user'}"

    def __repr__(self) -> str:
        return f"<DMLane id={self.id} recipient={self.recipient!r}>"
