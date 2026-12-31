from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any, ClassVar, Generic, TypeVar

from ..enums import ComponentType
from ..message import Message, PartialMessage
from ..payload import Payload
from .item import InteractiveItem, Item

if TYPE_CHECKING:
    from ..interactions import EphemeralMessage, Interaction
    from .view import MessageView

__all__ = ("DynamicItem",)

_log = logging.getLogger(__name__)

ItemT = TypeVar("ItemT", bound=InteractiveItem[Any])

V2_TYPES = frozenset((9, 10, 12, 13, 14, 17))


class DynamicItem(Item[Any], Generic[ItemT]):
    """A button or a menu that keeps data in its ``custom_id``.

    Subclass it with a template such as ``template=r"vote:(?P<poll>[0-9]+)"``, override
    :meth:`from_custom_id` and :meth:`callback`, and register the class with
    :meth:`veiled.Client.add_dynamic_items`. It then works after a restart of the bot.
    """

    template: ClassVar[re.Pattern[str]]

    def __init_subclass__(cls, *, template: str | re.Pattern[str] | None = None) -> None:
        super().__init_subclass__()
        if template is not None:
            cls.template = re.compile(template)

    def __init__(self, item: ItemT, *, row: int | None = None) -> None:
        if not hasattr(type(self), "template"):
            raise TypeError(f"{type(self).__name__} needs a template.")
        if not isinstance(item, InteractiveItem) or not item.is_dispatchable():
            raise TypeError("A DynamicItem needs a button or a menu that users can use.")
        self.item = item
        super().__init__(row=item.row if row is None else row)
        self.type: ComponentType = item.type
        self._width = item._width
        self.custom_id = item.custom_id

    @property
    def custom_id(self) -> str:
        """The ``custom_id`` of the item. It must fit the template."""
        return self.item.custom_id

    @custom_id.setter
    def custom_id(self, value: str) -> None:
        if self.template.fullmatch(value) is None:
            raise ValueError(f"The custom_id {value!r} does not fit the template {self.template.pattern!r}.")
        self.item.custom_id = value

    @classmethod
    async def from_custom_id(
        cls, interaction: Interaction[Any], item: Item[Any], match: re.Match[str], /
    ) -> DynamicItem[Any]:
        """Create the item from the ``custom_id``. You must override this method."""
        raise NotImplementedError("A DynamicItem must override from_custom_id().")

    def is_dispatchable(self) -> bool:
        """Return whether a user can use the item."""
        return True

    def _component_key(self) -> tuple[int, str] | None:
        return self.item._component_key()

    def _select(self, values: list[Any]) -> None:
        self.item._select(values)

    def to_component_dict(self) -> Payload:
        """Return the item in the format of the Veiled API."""
        return self.item.to_component_dict()

    @classmethod
    async def _dispatch(
        cls,
        interaction: Interaction[Any],
        component_type: int,
        custom_id: str,
        match: re.Match[str],
        values: list[Any],
    ) -> None:
        try:
            view = await _load_view(interaction)
            base = view._find(component_type, custom_id)
            if base is None:
                _log.warning("The message no longer has the component %r.", custom_id)
                return
            item = await cls.from_custom_id(interaction, base, match)
            base._parent._swap(base, item)
            item._select(values)
            if await item.interaction_check(interaction):
                await item.callback(interaction)
        except Exception:
            _log.exception("Ignoring exception in the dynamic item %s.", cls.__name__)


async def _load_view(interaction: Interaction[Any]) -> MessageView:
    from .view import LayoutView, View  # noqa: PLC0415

    message: Any = interaction.message
    if isinstance(message, PartialMessage) and not (isinstance(message, Message) and message.components):
        message = await message.fetch()
    source: Message | EphemeralMessage = message
    is_layout = any(item.get("type") in V2_TYPES for item in source.components)
    return LayoutView.from_message(source) if is_layout else View.from_message(source)
