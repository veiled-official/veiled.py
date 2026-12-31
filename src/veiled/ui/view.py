from __future__ import annotations

import asyncio
import logging
import secrets
from typing import TYPE_CHECKING, Any, Self

from ..payload import Payload
from .action_row import ROW_WIDTH, ActionRow
from .holder import ItemHolder
from .item import Item
from .layout import LAYOUT_ITEMS

if TYPE_CHECKING:
    from ..interactions import EphemeralMessage, Interaction
    from ..message import Message
    from ..state.views import ViewStore
    from .dynamic import DynamicItem

__all__ = ("LayoutView", "View")

_log = logging.getLogger(__name__)

MAX_ROWS = 5
MAX_COMPONENTS = 40


class BaseView(ItemHolder):
    """What views and modals have in common: items, a timeout and the way to stop."""

    _is_message_view = False

    def __init__(self, *, timeout: float | None = 180.0) -> None:
        self.id = secrets.token_hex(16)
        self._items = []
        self._timeout = timeout
        self._timer: asyncio.TimerHandle | None = None
        self._store: ViewStore | None = None
        self._finished = asyncio.Event()
        self._timed_out = False
        self._adopt_members()

    @property
    def timeout(self) -> float | None:
        """The seconds without a use after which the view stops. ``None`` means never."""
        return self._timeout

    @timeout.setter
    def timeout(self, value: float | None) -> None:
        self._timeout = value
        if self._store is not None:
            self._restart_timer()

    @property
    def total_children_count(self) -> int:
        """The number of items, including the items inside others."""
        return sum(1 for _ in self.walk_children())

    async def interaction_check(self, interaction: Interaction[Any], /) -> bool:
        """Decide whether a user may use the items."""
        return True

    async def on_timeout(self) -> None:
        """Run after the timeout."""

    def is_finished(self) -> bool:
        """Return whether the view stopped or timed out."""
        return self._finished.is_set()

    def is_dispatching(self) -> bool:
        """Return whether the view waits for uses."""
        return self._store is not None and not self.is_finished()

    def is_persistent(self) -> bool:
        """Return whether the view has no timeout and every item has its own ``custom_id``."""
        return self._timeout is None and all(item.is_persistent() for item in self.walk_children())

    def stop(self) -> None:
        """Stop the view. It ignores later uses."""
        self._pause()
        self._finished.set()
        if self._store is not None:
            self._store.discard(self)

    async def wait(self) -> bool:
        """Wait until the view stops. Return whether it timed out."""
        await self._finished.wait()
        return self._timed_out

    def _activate(self, store: ViewStore) -> None:
        self._store = store
        self._restart_timer()

    def _pause(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _restart_timer(self) -> None:
        self._pause()
        if self._timeout is not None and not self.is_finished():
            self._timer = asyncio.get_running_loop().call_later(self._timeout, self._expire)

    def _expire(self) -> None:
        self._timed_out = True
        self.stop()
        if self._store is not None:
            self._store.spawn(self._run_timeout())

    async def _run_timeout(self) -> None:
        try:
            await self.on_timeout()
        except Exception:
            _log.exception("on_timeout of %r failed.", self)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} timeout={self._timeout} children={len(self._items)}>"


class MessageView(BaseView):
    """Base class of the views that a message can show."""

    _is_message_view = True

    def to_components(self) -> list[Payload]:
        """Return the view in the format of the Veiled API."""
        raise NotImplementedError

    async def on_error(self, interaction: Interaction[Any], error: Exception, item: Item[Any], /) -> None:
        """Handle an exception from a callback or a check. The default logs it."""
        _log.error("Ignoring exception in view %r for item %r", self, item, exc_info=error)

    @classmethod
    def from_message(cls, message: Message | EphemeralMessage, /, *, timeout: float | None = 180.0) -> Self:
        """Create a view from the components of a message. The items have no callbacks."""
        view = cls(timeout=timeout)
        view.clear_items()
        view._read(message.components)
        return view

    def _read(self, components: list[Payload]) -> None:
        raise NotImplementedError

    def _is_dispatchable(self) -> bool:
        return any(item.is_dispatchable() for item in self.walk_children())

    def _custom_ids(self) -> list[tuple[int, str]]:
        return [key for item in self.walk_children() if (key := item._component_key())]

    def _find(self, component_type: int, custom_id: str) -> Item[Any] | None:
        wanted = (component_type, custom_id)
        return next((item for item in self.walk_children() if item._component_key() == wanted), None)

    def _dynamic_classes(self) -> list[type[DynamicItem[Any]]]:
        return [type(item) for item in self.walk_children() if hasattr(item, "template")]  # type: ignore[misc]

    async def _dispatch(self, interaction: Interaction[Any], item: Item[Any]) -> None:
        self._restart_timer()
        try:
            allowed = await item.interaction_check(interaction) and await self.interaction_check(interaction)
            if allowed:
                await item.callback(interaction)
        except Exception as error:
            await self.on_error(interaction, error, item)


class View(MessageView):
    """Up to five rows of buttons and menus below a message.

    Subclass it and use :func:`button` and :func:`select`, or call :meth:`add_item`. After ``timeout`` seconds
    without a use, the view stops.
    """

    def to_components(self) -> list[Payload]:
        """Return the view in the format of the Veiled API."""
        rows = [row for row in _arrange(self._items) if row]
        return [{"type": 1, "components": [item.to_component_dict() for item in row]} for row in rows]

    def _accept(self, item: Item[Any]) -> None:
        if not (item.is_dispatchable() or item._width == 1):
            raise TypeError(f"A View cannot hold a {type(item).__name__}. Use a LayoutView.")
        _arrange([*self._items, item])

    def _read(self, components: list[Payload]) -> None:
        from .reader import read_item  # noqa: PLC0415

        for number, data in enumerate(components):
            row = read_item(data)
            if not isinstance(row, ActionRow):
                raise ValueError("This message has a layout. Use LayoutView.from_message().")
            for item in row.children:
                item.row = number
                self.add_item(item)


class LayoutView(MessageView):
    """A message that consists of texts, images, containers and rows.

    A message with a layout cannot have ``content`` or ``embeds``. Buttons and menus go in an
    :class:`ActionRow`.
    """

    def to_components(self) -> list[Payload]:
        """Return the view in the format of the Veiled API."""
        return [item.to_component_dict() for item in self._items]

    def _accept(self, item: Item[Any]) -> None:
        if not isinstance(item, tuple(LAYOUT_ITEMS)):
            raise TypeError(f"A LayoutView cannot hold a {type(item).__name__}. Buttons go in an ActionRow.")
        if self.total_children_count + sum(1 for _ in item._walk()) > MAX_COMPONENTS:
            raise ValueError(f"A LayoutView can hold at most {MAX_COMPONENTS} items.")

    def _read(self, components: list[Payload]) -> None:
        from .reader import read_item  # noqa: PLC0415

        for data in components:
            self.add_item(read_item(data))


def _arrange(items: list[Item[Any]]) -> list[list[Item[Any]]]:
    """Give each item a row. Items with a fixed row take their places first."""
    space = [ROW_WIDTH] * MAX_ROWS
    places: dict[int, int] = {}
    fixed = [index for index, item in enumerate(items) if item.row is not None]
    free = [index for index, item in enumerate(items) if item.row is None]
    for index in (*fixed, *free):
        item = items[index]
        choices = range(MAX_ROWS) if item.row is None else (item.row,)
        row = next((row for row in choices if space[row] >= item._width), None)
        if row is None:
            raise ValueError("The view has no space for this item. A row holds five buttons or one menu.")
        space[row] -= item._width
        places[index] = row
    return [[item for index, item in enumerate(items) if places[index] == row] for row in range(MAX_ROWS)]
