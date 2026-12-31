from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Any, get_origin

from ..callables import Callback, call_bound, is_method, read_signature
from ..enums import AppCommandOptionType
from ..lane_type import LANE_TYPE_NUMBERS, LaneType
from ..payload import Payload
from .choice import Choice
from .names import check_description, check_name
from .transformers import (
    CHOICE_TYPES,
    MappedTransformer,
    Transformer,
    ValueTransformer,
    find_transformer,
    split_optional,
)

if TYPE_CHECKING:
    from ..interactions import Interaction
    from .commands import Command

__all__ = ("Parameter",)

EMPTY = inspect.Parameter.empty
MAX_OPTIONS = 25
MAX_CHOICES = 25


class Parameter:
    """An option of a command. ``name`` is the Python name and ``display_name`` the name that users see."""

    command: Command

    def __init__(self, name: str, transformer: Transformer, *, default: Any, required: bool) -> None:
        self.name = name
        self.display_name = name
        self.description = "…"
        self.default = default
        self.required = required
        self._transformer = transformer
        self._choices = transformer.choices
        self._suggest: Callback | None = None

    @property
    def type(self) -> AppCommandOptionType:
        """The type of the option."""
        return self._transformer.type

    @property
    def choices(self) -> list[Choice[Any]]:
        """The fixed choices."""
        return list(self._choices or ())

    @property
    def lane_types(self) -> list[LaneType]:
        """The types of lanes that the user can pick."""
        return self._transformer.lane_types

    @property
    def min_value(self) -> int | float | None:
        """The lowest number, or the shortest length of a text."""
        return self._transformer.min_value

    @property
    def max_value(self) -> int | float | None:
        """The highest number, or the longest length of a text."""
        return self._transformer.max_value

    @property
    def autocomplete(self) -> bool:
        """Whether the option has suggestions."""
        return self._suggest is not None or self._transformer.has_autocomplete()

    def _set_choices(self, choices: list[Choice[Any]]) -> None:
        if self.type not in CHOICE_TYPES:
            raise TypeError(f"The option {self.name!r} cannot have choices.")
        if len(choices) > MAX_CHOICES:
            raise ValueError(f"An option can have at most {MAX_CHOICES} choices.")
        self._choices = choices
        if isinstance(self._transformer, _ChoiceTransformer):
            self._transformer = MappedTransformer(self.type, choices, {item.value: item for item in choices})

    def _set_autocomplete(self, function: Callback) -> None:
        if self.type not in CHOICE_TYPES:
            raise TypeError(f"The option {self.name!r} cannot have autocomplete.")
        if self._choices:
            raise TypeError(f"The option {self.name!r} already has fixed choices.")
        self._suggest = function

    async def _suggestions(
        self, interaction: Interaction[Any], value: Any, binding: Any
    ) -> list[Choice[Any]]:
        if self._suggest is None:
            return await self._transformer.autocomplete(interaction, value)
        found: list[Choice[Any]] = await call_bound(self._suggest, binding, interaction, value)
        return found

    def _check(self) -> None:
        if isinstance(self._transformer, _ChoiceTransformer):
            raise TypeError(f"The option {self.name!r} is a Choice, so it needs @choices().")

    def to_dict(self) -> Payload:
        """Return the option in the format of the Veiled API."""
        self._check()
        body: Payload = {
            "type": self.type.value,
            "name": self.display_name,
            "description": self.description,
            "required": self.required,
        }
        if self._choices:
            body["choices"] = [choice.to_dict() for choice in self._choices]
        if self.autocomplete:
            body["autocomplete"] = True
        if self.lane_types:
            body["channel_types"] = [LANE_TYPE_NUMBERS[kind] for kind in self.lane_types]
        limits = (
            ("min_length", "max_length")
            if self.type is AppCommandOptionType.string
            else ("min_value", "max_value")
        )
        for key, limit in zip(limits, (self.min_value, self.max_value), strict=True):
            if limit is not None:
                body[key] = limit
        return body

    def __repr__(self) -> str:
        return f"<Parameter name={self.name!r} type={self.type.name}>"


class _ChoiceTransformer(ValueTransformer):
    """Stands for ``Choice[str]`` until the decorator names the choices."""


def read_options(callback: Callback) -> dict[str, Parameter]:
    """Return the options of a callback."""
    skip = 2 if is_method(callback) else 1
    found = read_signature(callback, skip=skip, first="interaction")
    options = {item.name: _read_option(item) for item in found}
    decorate_options(callback, options)
    return options


def decorate_options(callback: Callback, options: dict[str, Parameter]) -> None:
    """Apply the decorators of a callback to its options."""
    for name, text in getattr(callback, "__app_command_descriptions__", {}).items():
        _option(options, name).description = check_description(str(text))
    for name, choices in getattr(callback, "__app_command_choices__", {}).items():
        _option(options, name)._set_choices(choices)
    for name, function in getattr(callback, "__app_command_autocompletes__", {}).items():
        _option(options, name)._set_autocomplete(function)
    for name, display_name in getattr(callback, "__app_command_names__", {}).items():
        _option(options, name).display_name = str(display_name)
    _check_options(options)


def _check_options(options: dict[str, Parameter]) -> None:
    if len(options) > MAX_OPTIONS:
        raise TypeError(f"A command can have at most {MAX_OPTIONS} options.")
    names = [check_name(option.display_name) for option in options.values()]
    if len(set(names)) != len(names):
        raise ValueError("Two options of the command have the same name.")
    for option in options.values():
        option._check()


def create_option(name: str, annotation: Any, default: Any) -> Parameter | None:
    """Create an option, or return ``None`` if the annotation is not supported."""
    annotation, optional = split_optional(annotation)
    if get_origin(annotation) is Choice:
        base = find_transformer(annotation.__args__[0])
        assert base is not None
        transformer: Transformer | None = _ChoiceTransformer(base.type)
    else:
        transformer = find_transformer(annotation)
    if transformer is None:
        return None
    required = default is EMPTY and not optional
    return Parameter(name, transformer, default=None if default is EMPTY else default, required=required)


def _read_option(source: inspect.Parameter) -> Parameter:
    if source.kind in (source.VAR_POSITIONAL, source.VAR_KEYWORD):
        raise TypeError(f"An application command cannot have the parameter *{source.name}.")
    if source.annotation is EMPTY:
        raise TypeError(f"The parameter {source.name!r} needs a type annotation.")
    option = create_option(source.name, source.annotation, source.default)
    if option is None:
        raise TypeError(f"An option cannot have the type {source.annotation!r} ({source.name!r}).")
    return option


def _option(options: dict[str, Parameter], name: str) -> Parameter:
    if name not in options:
        raise TypeError(f"The command has no parameter {name!r}.")
    return options[name]
