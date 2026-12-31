from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Coroutine
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..interactions import Interaction
    from ..ui.dynamic import DynamicItem
    from ..ui.item import Item
    from ..ui.modal import Modal
    from ..ui.view import BaseView, MessageView

_log = logging.getLogger(__name__)


class ViewStore:
    """Finds the view, the dynamic item or the modal that an interaction belongs to."""

    def __init__(self) -> None:
        self._sent: dict[str, MessageView] = {}
        self._persistent: dict[tuple[int, str], MessageView] = {}
        self._modals: dict[tuple[int, str], Modal] = {}
        self._dynamic: dict[re.Pattern[str], type[DynamicItem[Any]]] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    def watch(self, view: MessageView | None, message_id: int | str) -> None:
        """Connect a message to the view that now shows on it."""
        key = str(message_id)
        if view is None:
            self._sent.pop(key, None)
            return
        self.add_dynamic(*view._dynamic_classes())
        if view.is_finished() or not view._is_dispatchable():
            self._sent.pop(key, None)
            return
        self._sent[key] = view
        view._activate(self)

    def add_persistent(self, view: MessageView, message_id: int | None) -> None:
        self.add_dynamic(*view._dynamic_classes())
        if message_id is not None:
            self._sent[str(message_id)] = view
        else:
            self._persistent.update(dict.fromkeys(view._custom_ids(), view))
        view._activate(self)

    def persistent(self) -> list[MessageView]:
        views = [*self._persistent.values(), *self._sent.values()]
        return [view for view in dict.fromkeys(views) if view.is_persistent()]

    def add_modal(self, modal: Modal, user_id: int) -> None:
        self._modals[user_id, modal.custom_id] = modal
        modal._activate(self)

    def add_dynamic(self, *items: type[DynamicItem[Any]]) -> None:
        self._dynamic.update({item.template: item for item in items})

    def remove_dynamic(self, *items: type[DynamicItem[Any]]) -> None:
        for item in items:
            if self._dynamic.get(item.template) is item:
                del self._dynamic[item.template]

    def discard(self, view: BaseView) -> None:
        """Forget a view that stopped or timed out."""
        self._sent = {key: item for key, item in self._sent.items() if item is not view}
        self._persistent = {key: item for key, item in self._persistent.items() if item is not view}
        self._modals = {key: item for key, item in self._modals.items() if item is not view}

    async def dispatch_component(
        self, interaction: Interaction[Any], component_type: int, custom_id: str, values: list[Any]
    ) -> None:
        for template, dynamic in tuple(self._dynamic.items()):
            match = template.fullmatch(custom_id)
            if match is not None:
                await dynamic._dispatch(interaction, component_type, custom_id, match, values)
                return
        key = str(interaction.message.id) if interaction.message is not None else ""
        views = (self._sent.get(key), self._persistent.get((component_type, custom_id)))
        found = next((hit for view in views if (hit := self._find(view, component_type, custom_id))), None)
        if found is None:
            _log.debug("No view handles the component %r.", custom_id)
            return
        view, item = found
        item._select(values)
        await view._dispatch(interaction, item)

    async def dispatch_modal(
        self, interaction: Interaction[Any], custom_id: str, inputs: dict[str, Any]
    ) -> None:
        modal = self._modals.get((interaction.user.id, custom_id))
        if modal is None:
            _log.debug("No modal handles the custom ID %r.", custom_id)
            return
        await modal._submit(interaction, inputs)

    def spawn(self, coroutine: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def close(self) -> None:
        """Stop the timers, so that no view times out after the client closed."""
        views: set[BaseView] = {*self._sent.values(), *self._persistent.values(), *self._modals.values()}
        for view in views:
            view._pause()

    @staticmethod
    def _find(
        view: MessageView | None, component_type: int, custom_id: str
    ) -> tuple[MessageView, Item[Any]] | None:
        item = None if view is None else view._find(component_type, custom_id)
        return None if view is None or item is None else (view, item)
