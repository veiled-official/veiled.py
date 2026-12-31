from __future__ import annotations

import secrets
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from ..callables import Callback, require_coroutine
from ..enums import ComponentType
from ..payload import Payload

if TYPE_CHECKING:
    from ..interactions import Interaction

__all__ = ("Item",)

V_co = TypeVar("V_co", covariant=True)
CallbackT = TypeVar("CallbackT", bound=Callback)

ITEM_FACTORY = "__veiled_ui_item__"


class Item(Generic[V_co]):
    """Base class of everything that a view or a modal can hold."""

    type: ComponentType
    _width = 5

    def __init__(self, *, row: int | None = None) -> None:
        self._parent: Any = None
        self._handler: Callback | None = None
        self._owner: Any = None
        self.row = row

    @property
    def row(self) -> int | None:
        """The row in a :class:`View`, from 0 to 4. ``None`` takes the first row with space."""
        return self._row

    @row.setter
    def row(self, value: int | None) -> None:
        if value is not None and not 0 <= value <= 4:
            raise ValueError("row must be between 0 and 4.")
        self._row = value

    @property
    def parent(self) -> Item[Any] | None:
        """The item that holds this item."""
        return self._parent if isinstance(self._parent, Item) else None

    @property
    def view(self) -> V_co | None:
        """The view that holds this item."""
        parent = self._parent
        while isinstance(parent, Item):
            parent = parent._parent
        return parent  # type: ignore[no-any-return]

    async def callback(self, interaction: Interaction[Any]) -> Any:
        """Run when a user uses the item. Override this method, or use a decorator."""
        if self._handler is not None:
            await self._handler(self._owner, interaction, self)

    async def interaction_check(self, interaction: Interaction[Any], /) -> bool:
        """Decide whether the callback runs."""
        return True

    def to_component_dict(self) -> Payload:
        """Return the item in the format of the Veiled API."""
        raise NotImplementedError

    def is_dispatchable(self) -> bool:
        """Return whether a user can use the item."""
        return False

    def is_persistent(self) -> bool:
        """Return whether the item still works after a restart of the bot."""
        return True

    def _component_key(self) -> tuple[int, str] | None:
        return None

    def _select(self, values: list[Any]) -> None:
        return None

    def _nested(self) -> list[Item[Any]]:
        return []

    def _walk(self) -> Iterator[Item[Any]]:
        yield self
        for item in self._nested():
            yield from item._walk()

    def __repr__(self) -> str:
        return f"<{type(self).__name__} type={self.type.name}>"


class InteractiveItem(Item[V_co]):
    """An item with a ``custom_id``."""

    def __init__(self, *, custom_id: str | None, row: int | None) -> None:
        super().__init__(row=row)
        self._fixed_id = custom_id is not None
        self._custom_id = secrets.token_hex(16) if custom_id is None else _check_id(custom_id)

    @property
    def custom_id(self) -> str:
        """The text that identifies the item. It is random unless you choose it."""
        return self._custom_id

    @custom_id.setter
    def custom_id(self, value: str) -> None:
        self._custom_id = _check_id(value)
        self._fixed_id = True

    def is_dispatchable(self) -> bool:
        return True

    def is_persistent(self) -> bool:
        return self._fixed_id

    def _component_key(self) -> tuple[int, str] | None:
        return self.type.value, self._custom_id


def mark(factory: Callable[[], Item[Any]]) -> Callable[[CallbackT], CallbackT]:
    """Turn a method into the callback of an item that each instance of the class creates."""

    def decorator(function: CallbackT) -> CallbackT:
        require_coroutine(function, "callback of an item")
        setattr(function, ITEM_FACTORY, factory)
        return function

    return decorator


def _check_id(value: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 100:
        raise ValueError("custom_id must be a text of 1 to 100 characters.")
    return value
