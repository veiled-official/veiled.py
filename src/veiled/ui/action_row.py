from __future__ import annotations

import builtins
from collections.abc import Callable
from typing import Any

from ..enums import ComponentType
from ..payload import Payload
from .button import button
from .holder import ItemHolder
from .item import ITEM_FACTORY, CallbackT, Item, V_co
from .select import BaseSelect, Select, select

__all__ = ("ActionRow",)

ROW_WIDTH = 5


class ActionRow(ItemHolder, Item[V_co]):
    """A row of up to five buttons, or one menu, in a :class:`LayoutView`."""

    type = ComponentType.action_row

    def __init__(self, *children: Item[Any]) -> None:
        super().__init__()
        self._items = []
        self._adopt_members()
        for child in children:
            self.add_item(child)

    def button(self, **settings: Any) -> Callable[[CallbackT], CallbackT]:
        """Add a button whose callback is the decorated method. The settings are those of :func:`button`."""
        return self._add_decorated(button(**settings))

    def select(
        self, *, cls: builtins.type[BaseSelect[Any]] = Select, **settings: Any
    ) -> Callable[[CallbackT], CallbackT]:
        """Add a menu whose callback is the decorated method. The settings are those of :func:`select`."""
        return self._add_decorated(select(cls=cls, **settings))

    def _add_decorated(self, mark: Callable[[CallbackT], CallbackT]) -> Callable[[CallbackT], CallbackT]:
        def decorator(function: CallbackT) -> CallbackT:
            marked: Any = mark(function)
            item: Item[Any] = getattr(marked, ITEM_FACTORY)()
            delattr(marked, ITEM_FACTORY)
            item._handler = function
            self.add_item(item)
            return function

        return decorator

    def _accept(self, item: Item[Any]) -> None:
        if not (item.is_dispatchable() or item._width == 1):
            raise TypeError(f"An ActionRow cannot hold a {type(item).__name__}.")
        if sum(child._width for child in self._items) + item._width > ROW_WIDTH:
            raise ValueError("An ActionRow holds at most five buttons or one menu.")

    def _nested(self) -> list[Item[Any]]:
        return self.children

    def to_component_dict(self) -> Payload:
        """Return the row in the format of the Veiled API."""
        return {"type": self.type.value, "components": [item.to_component_dict() for item in self._items]}
