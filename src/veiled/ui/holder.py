from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any, Self

from ..callables import members_of
from .item import ITEM_FACTORY, Item


class ItemHolder:
    """Holds items. Views, modals, rows and containers use it."""

    _items: list[Item[Any]]

    @property
    def children(self) -> list[Item[Any]]:
        """The items, without the items inside them."""
        return list(self._items)

    def add_item(self, item: Item[Any]) -> Self:
        """Add an item and return this object."""
        if not isinstance(item, Item):
            raise TypeError(f"Pass an Item, not {type(item).__name__}.")
        self._accept(item)
        self._items.append(item)
        item._parent = self
        return self

    def remove_item(self, item: Item[Any]) -> Self:
        """Remove an item. An unknown item has no effect."""
        if item in self._items:
            self._items.remove(item)
            item._parent = None
        return self

    def clear_items(self) -> Self:
        """Remove every item."""
        for item in self.children:
            self.remove_item(item)
        return self

    def walk_children(self) -> Iterator[Item[Any]]:
        """Iterate over every item, including the items inside others."""
        for item in self.children:
            yield from item._walk()

    def _accept(self, item: Item[Any]) -> None:
        """Raise if the item does not fit."""

    def _swap(self, old: Item[Any], new: Item[Any]) -> None:
        self._items[self._items.index(old)] = new
        new._parent = self

    def _adopt_members(self) -> None:
        """Give this instance its own copy of every item that its class defines."""
        copies: dict[int, Any] = {}
        for name, member in members_of(type(self)).items():
            if isinstance(member, Item):
                item = copy.deepcopy(member, copies)
                top_level = member._parent is None
            elif hasattr(member, ITEM_FACTORY):
                item = getattr(member, ITEM_FACTORY)()
                item._handler = member
                top_level = True
            else:
                continue
            if top_level:
                self.add_item(item)
            setattr(self, name, item)
        for item in self.walk_children():
            if item._handler is not None and item._owner is None:
                item._owner = self
                setattr(self, item._handler.__name__, item)
