from __future__ import annotations

from typing import Generic, TypeVar

from ..payload import Payload

__all__ = ("Choice",)

ChoiceT = TypeVar("ChoiceT", str, int, float)


class Choice(Generic[ChoiceT]):
    """A value that the user can pick. ``name`` is the text that the user sees."""

    def __init__(self, *, name: str, value: ChoiceT) -> None:
        self.name = name
        self.value: ChoiceT = value

    def to_dict(self) -> Payload:
        """Return the choice in the format of the Veiled API."""
        return {"name": self.name, "value": self.value}

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Choice) and (other.name, other.value) == (self.name, self.value)

    def __hash__(self) -> int:
        return hash((self.name, self.value))

    def __repr__(self) -> str:
        return f"Choice(name={self.name!r}, value={self.value!r})"
