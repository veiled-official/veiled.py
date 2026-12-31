from __future__ import annotations

from datetime import datetime

from .utils import snowflake_time

__all__ = ("Object",)


class Object:
    """Anything with a Veiled ID. Two objects of one class are equal when their IDs are equal."""

    id: int

    def __init__(self, id: int) -> None:
        self.id = int(id)

    @property
    def created_at(self) -> datetime:
        """The UTC creation time, read from the ID."""
        return snowflake_time(self.id)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Object) and type(other) is type(self) and other.id == self.id

    def __hash__(self) -> int:
        return self.id >> 22

    def __repr__(self) -> str:
        name = getattr(self, "name", None)
        return f"<{type(self).__name__} id={self.id}{f' name={name!r}' if name is not None else ''}>"
