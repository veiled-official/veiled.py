from __future__ import annotations

from typing import Any

from ..components import present
from ..enums import ComponentType
from ..payload import Payload
from .item import Item, V_co
from .select import Select
from .text_input import TextInput

__all__ = ("Label",)


class Label(Item[V_co]):
    """Gives a text field or a menu of a :class:`Modal` a name and a description."""

    type = ComponentType.label

    def __init__(self, *, text: str, component: Item[Any], description: str | None = None) -> None:
        super().__init__()
        if not isinstance(component, (TextInput, Select)):
            raise TypeError("Veiled allows only a TextInput or a Select in a Label.")
        self.text = text
        self.description = description
        self.component = component
        component._parent = self

    def _nested(self) -> list[Item[Any]]:
        return [self.component]

    def to_component_dict(self) -> Payload:
        """Return the label in the format of the Veiled API."""
        component = self.component
        body = component._modal_dict() if isinstance(component, Select) else component.to_component_dict()
        return present(type=self.type.value, label=self.text, description=self.description, component=body)
