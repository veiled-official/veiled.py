from __future__ import annotations

from typing import Any

from ..components import present
from ..enums import ComponentType, TextStyle
from ..payload import Payload
from .item import InteractiveItem, V_co

__all__ = ("TextInput",)


class TextInput(InteractiveItem[V_co]):
    """A text field of a :class:`Modal`. It needs a ``label``, or a :class:`Label` around it."""

    type = ComponentType.text_input

    def __init__(
        self,
        *,
        label: str | None = None,
        style: TextStyle = TextStyle.short,
        custom_id: str | None = None,
        placeholder: str | None = None,
        default: str | None = None,
        required: bool = True,
        min_length: int | None = None,
        max_length: int | None = None,
        row: int | None = None,
    ) -> None:
        super().__init__(custom_id=custom_id, row=row)
        self.label = label
        self.style = style
        self.placeholder = placeholder
        self.default = default
        self.required = required
        self.min_length = min_length
        self.max_length = max_length
        self._value: str | None = None

    @property
    def value(self) -> str:
        """The text of the user, or the default before the user sends the form."""
        return (self.default or "") if self._value is None else self._value

    def is_dispatchable(self) -> bool:
        """Return whether a user can use the item. A field works only through its modal."""
        return False

    def _select(self, values: list[Any]) -> None:
        self._value = values[0]

    def to_component_dict(self) -> Payload:
        """Return the field in the format of the Veiled API."""
        return present(
            type=self.type.value,
            custom_id=self.custom_id,
            style=self.style.value,
            label=self.label,
            placeholder=self.placeholder,
            value=self.default,
            required=self.required,
            min_length=self.min_length,
            max_length=self.max_length,
        )

    def __str__(self) -> str:
        return self.value
