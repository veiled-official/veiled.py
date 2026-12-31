from __future__ import annotations

import re
from typing import Self

__all__ = ("PartialEmoji",)

_CUSTOM = re.compile(r"<(a?):(\w+):(\d+)>")


class PartialEmoji:
    """An emoji in a reaction. ``id`` is ``None`` for a Unicode emoji."""

    def __init__(self, *, name: str, id: int | None = None, animated: bool = False) -> None:
        self.name = name
        self.id = id
        self.animated = animated

    @classmethod
    def from_str(cls, value: str) -> Self:
        """Read a Unicode emoji or a text such as ``<:name:123>``."""
        custom = _CUSTOM.fullmatch(value)
        if custom is None:
            return cls(name=value)
        return cls(name=custom[2], id=int(custom[3]), animated=bool(custom[1]))

    def is_custom_emoji(self) -> bool:
        """Return whether this is an emoji of a room."""
        return self.id is not None

    def is_unicode_emoji(self) -> bool:
        """Return whether this is a Unicode emoji."""
        return self.id is None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, PartialEmoji):
            return False
        return (self.id or self.name) == (other.id or other.name)

    def __hash__(self) -> int:
        return hash(self.id or self.name)

    def __str__(self) -> str:
        if self.id is None:
            return self.name
        return f"<{'a' if self.animated else ''}:{self.name}:{self.id}>"

    def __repr__(self) -> str:
        return f"<PartialEmoji name={self.name!r} id={self.id} animated={self.animated}>"
