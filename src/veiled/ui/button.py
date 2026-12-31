from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..components import emoji_body, present, read_emoji
from ..emoji import PartialEmoji
from ..enums import ButtonStyle, ComponentType
from ..payload import Payload
from .item import CallbackT, InteractiveItem, V_co, mark

__all__ = ("Button", "button")


class Button(InteractiveItem[V_co]):
    """A button. A button with ``url`` opens a link and has no callback."""

    type = ComponentType.button
    _width = 1

    def __init__(
        self,
        *,
        style: ButtonStyle = ButtonStyle.secondary,
        label: str | None = None,
        disabled: bool = False,
        custom_id: str | None = None,
        url: str | None = None,
        emoji: str | PartialEmoji | None = None,
        row: int | None = None,
    ) -> None:
        if url is not None and custom_id is not None:
            raise TypeError("A button takes url or custom_id, not both.")
        super().__init__(custom_id=custom_id, row=row)
        self.style = ButtonStyle.link if url is not None else style
        self.label = None if label is None else str(label)
        self.disabled = disabled
        self.url = url
        self.emoji = emoji

    @property
    def emoji(self) -> PartialEmoji | None:
        """The emoji on the button."""
        return self._emoji

    @emoji.setter
    def emoji(self, value: str | PartialEmoji | None) -> None:
        self._emoji = read_emoji(value)

    def is_dispatchable(self) -> bool:
        """Return whether a user can use the item."""
        return self.url is None

    def is_persistent(self) -> bool:
        """Return whether the item still works after a restart of the bot."""
        return self.url is not None or super().is_persistent()

    def _component_key(self) -> tuple[int, str] | None:
        return super()._component_key() if self.url is None else None

    def to_component_dict(self) -> Payload:
        """Return the button in the format of the Veiled API."""
        return present(
            type=self.type.value,
            style=self.style.value,
            label=self.label,
            emoji=emoji_body(self.emoji),
            disabled=self.disabled or None,
            url=self.url,
            custom_id=self.custom_id if self.url is None else None,
        )


def button(
    *,
    label: str | None = None,
    custom_id: str | None = None,
    disabled: bool = False,
    style: ButtonStyle = ButtonStyle.secondary,
    emoji: str | PartialEmoji | None = None,
    row: int | None = None,
) -> Callable[[CallbackT], CallbackT]:
    """Turn a method into the callback of a button. It receives the interaction and the button."""

    def create() -> Button[Any]:
        return Button(label=label, custom_id=custom_id, disabled=disabled, style=style, emoji=emoji, row=row)

    return mark(create)
