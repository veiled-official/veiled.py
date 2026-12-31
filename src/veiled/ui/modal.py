from __future__ import annotations

import logging
import secrets
from typing import TYPE_CHECKING, Any, ClassVar

from ..payload import Payload
from .item import Item
from .label import Label
from .text_input import TextInput
from .view import BaseView

if TYPE_CHECKING:
    from ..interactions import Interaction

__all__ = ("Modal",)

_log = logging.getLogger(__name__)

MAX_INPUTS = 5


class Modal(BaseView):
    """A form with up to five fields. Open it with ``interaction.response.send_modal()``.

    Set the title with ``class Feedback(ui.Modal, title="Feedback")``, define the fields as class attributes
    and override :meth:`on_submit`.
    """

    _default_title: ClassVar[str | None] = None

    def __init_subclass__(cls, *, title: str | None = None) -> None:
        super().__init_subclass__()
        if title is not None:
            cls._default_title = title

    def __init__(
        self, *, title: str | None = None, timeout: float | None = None, custom_id: str | None = None
    ) -> None:
        super().__init__(timeout=timeout)
        chosen = self._default_title if title is None else title
        if chosen is None:
            raise ValueError("A modal needs a title.")
        self.title = chosen
        self.custom_id = secrets.token_hex(16) if custom_id is None else custom_id

    async def on_submit(self, interaction: Interaction[Any], /) -> None:
        """Run when the user sends the form."""

    async def on_error(self, interaction: Interaction[Any], error: Exception, /) -> None:
        """Handle an exception from :meth:`on_submit` or the check. The default logs it."""
        _log.error("Ignoring exception in modal %r", self, exc_info=error)

    def to_dict(self) -> Payload:
        """Return the form in the format of the Veiled API."""
        ordered = sorted(self._items, key=lambda item: MAX_INPUTS if item.row is None else item.row)
        return {
            "custom_id": self.custom_id,
            "title": self.title,
            "components": [_layout(item) for item in ordered],
        }

    def _accept(self, item: Item[Any]) -> None:
        if not isinstance(item, (Label, TextInput)):
            raise TypeError(f"A Modal cannot hold a {type(item).__name__}. Put a Select in a Label.")
        if len(self._items) >= MAX_INPUTS:
            raise ValueError(f"A Modal can hold at most {MAX_INPUTS} fields.")

    async def _submit(self, interaction: Interaction[Any], inputs: dict[str, Any]) -> None:
        for item in self.walk_children():
            key = item._component_key()
            if key is not None and key[1] in inputs:
                item._select(inputs[key[1]])
        try:
            if not await self.interaction_check(interaction):
                return
            await self.on_submit(interaction)
            if not interaction.response.is_done():
                await interaction.response.defer()
        except Exception as error:
            await self.on_error(interaction, error)
        else:
            self.stop()


def _layout(item: Item[Any]) -> Payload:
    if isinstance(item, TextInput):
        if item.label is None:
            raise ValueError("A TextInput needs a label, or a Label around it.")
        return {"type": 1, "components": [item.to_component_dict()]}
    return item.to_component_dict()
