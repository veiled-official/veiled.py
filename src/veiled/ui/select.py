from __future__ import annotations

from collections.abc import Callable, Sequence
from contextvars import ContextVar
from typing import Any, ClassVar

from ..components import SelectOption, present
from ..emoji import PartialEmoji
from ..enums import ComponentType
from ..lane_type import LANE_TYPE_NUMBERS, LaneType
from ..object import Object
from ..payload import Payload
from ..role import Role
from ..user import User
from .item import CallbackT, InteractiveItem, V_co, mark

__all__ = ("LaneSelect", "MentionableSelect", "RoleSelect", "Select", "UserSelect", "select")

MAX_OPTIONS = 25

_selected: ContextVar[dict[str, list[Any]] | None] = ContextVar("veiled_selected", default=None)


class BaseSelect(InteractiveItem[V_co]):
    """Base class of every menu."""

    def __init__(
        self,
        *,
        custom_id: str | None = None,
        placeholder: str | None = None,
        min_values: int = 1,
        max_values: int = 1,
        disabled: bool = False,
        required: bool = True,
        row: int | None = None,
    ) -> None:
        super().__init__(custom_id=custom_id, row=row)
        self.placeholder = placeholder
        self.min_values = min_values
        self.max_values = max_values
        self.disabled = disabled
        self.required = required
        self._values: list[Any] = []

    @property
    def values(self) -> list[Any]:
        """What the user chose. Two users can use one menu at the same time without mixing the values."""
        chosen = _selected.get()
        return list(self._values if chosen is None else chosen.get(self.custom_id, self._values))

    def _select(self, values: list[Any]) -> None:
        self._values = values
        _selected.set({**(_selected.get() or {}), self.custom_id: values})

    def to_component_dict(self) -> Payload:
        """Return the menu in the format of the Veiled API."""
        return present(
            type=self.type.value,
            custom_id=self.custom_id,
            placeholder=self.placeholder,
            min_values=self.min_values,
            max_values=self.max_values,
            disabled=self.disabled or None,
        )


class Select(BaseSelect[V_co]):
    """A menu with your own options. ``values`` holds the values of the chosen options.

    ``required`` counts only in a modal.
    """

    type = ComponentType.string_select

    def __init__(self, *, options: Sequence[SelectOption] = (), **settings: Any) -> None:
        super().__init__(**settings)
        self.options = list(options)

    @property
    def options(self) -> list[SelectOption]:
        """The options."""
        return self._options

    @options.setter
    def options(self, value: list[SelectOption]) -> None:
        if not all(isinstance(option, SelectOption) for option in value):
            raise TypeError("Each option must be a SelectOption.")
        self._options = value

    def add_option(
        self,
        *,
        label: str,
        value: str | None = None,
        description: str | None = None,
        emoji: str | PartialEmoji | None = None,
        default: bool = False,
    ) -> None:
        """Create an option and add it."""
        self.append_option(
            SelectOption(label=label, value=value, description=description, emoji=emoji, default=default)
        )

    def append_option(self, option: SelectOption) -> None:
        """Add an option."""
        if len(self._options) >= MAX_OPTIONS:
            raise ValueError(f"A menu can have at most {MAX_OPTIONS} options.")
        self._options.append(option)

    def to_component_dict(self) -> Payload:
        """Return the menu in the format of the Veiled API."""
        return {**super().to_component_dict(), "options": [option.to_dict() for option in self._options]}

    def _modal_dict(self) -> Payload:
        if self.disabled:
            raise ValueError("A menu in a modal cannot be disabled.")
        body = {**self.to_component_dict(), "required": self.required}
        if not self.required and self.min_values == 1:
            body["min_values"] = 0
        return body


class _EntitySelect(BaseSelect[V_co]):
    _default_type: ClassVar[str | None] = None

    def __init__(self, *, default_values: Sequence[Object] = (), **settings: Any) -> None:
        super().__init__(**settings)
        self.default_values = list(default_values)

    def to_component_dict(self) -> Payload:
        """Return the menu in the format of the Veiled API."""
        body = super().to_component_dict()
        if self.default_values:
            body["default_values"] = [
                {"id": str(item.id), "type": self._default_type or _kind_of(item)}
                for item in self.default_values
            ]
        return body


class UserSelect(_EntitySelect[V_co]):
    """A menu of the members of the room. ``values`` holds members, or users if a member is unknown."""

    type = ComponentType.user_select
    _default_type = "user"


class RoleSelect(_EntitySelect[V_co]):
    """A menu of the roles of the room. ``values`` holds :class:`veiled.Role` objects."""

    type = ComponentType.role_select
    _default_type = "role"


class MentionableSelect(_EntitySelect[V_co]):
    """A menu of the members and roles of the room."""

    type = ComponentType.mentionable_select


class LaneSelect(_EntitySelect[V_co]):
    """A menu of the lanes of the room. ``lane_types`` limits the choice."""

    type = ComponentType.lane_select
    _default_type = "channel"

    def __init__(self, *, lane_types: Sequence[LaneType] = (), **settings: Any) -> None:
        super().__init__(**settings)
        self.lane_types = list(lane_types)

    def to_component_dict(self) -> Payload:
        """Return the menu in the format of the Veiled API."""
        body = super().to_component_dict()
        if self.lane_types:
            body["channel_types"] = [LANE_TYPE_NUMBERS[kind] for kind in self.lane_types]
        return body


def select(*, cls: type[BaseSelect[Any]] = Select, **settings: Any) -> Callable[[CallbackT], CallbackT]:
    """Turn a method into the callback of a menu. The settings are those of ``cls``."""
    if not issubclass(cls, BaseSelect):
        raise TypeError("cls must be a menu class such as UserSelect.")
    if "options" in settings:
        settings["options"] = list(settings["options"])
    cls(**settings)

    def create() -> BaseSelect[Any]:
        fresh = dict(settings)
        if "options" in fresh:
            fresh["options"] = [SelectOption.from_dict(option.to_dict()) for option in fresh["options"]]
        return cls(**fresh)

    return mark(create)


def _kind_of(item: Object) -> str:
    if isinstance(item, User):
        return "user"
    if isinstance(item, Role):
        return "role"
    raise TypeError("default_values of a MentionableSelect must be users and roles.")
