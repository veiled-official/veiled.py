from __future__ import annotations

import inspect
import sys
from collections.abc import Callable
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, get_type_hints

from ...errors import ClientException
from .errors import NoPrivateMessage

if TYPE_CHECKING:
    from .context import Context

__all__ = ("Author", "CurrentLane", "CurrentRoom", "Parameter", "param", "parameter")

if sys.version_info >= (3, 14):
    from annotationlib import Format

EMPTY = inspect.Parameter.empty


class Parameter(inspect.Parameter):
    """A parameter of a command."""

    __slots__ = ("description", "displayed_default", "displayed_name")

    def __init__(
        self,
        name: str,
        kind: Any,
        *,
        default: Any = EMPTY,
        annotation: Any = EMPTY,
        description: str | None = None,
        displayed_default: str | None = None,
        displayed_name: str | None = None,
    ) -> None:
        super().__init__(name, kind, default=default, annotation=annotation)
        self.description = description
        self.displayed_name = displayed_name
        if displayed_default is None and default is not EMPTY and not callable(default):
            displayed_default = str(default)
        self.displayed_default = displayed_default

    @property
    def required(self) -> bool:
        """Whether the parameter has no default."""
        return self.default is EMPTY

    @property
    def converter(self) -> Any:
        """The converter of the parameter."""
        if self.annotation is not EMPTY:
            return self.annotation
        return (
            str
            if self.default is EMPTY or self.default is None or callable(self.default)
            else type(self.default)
        )

    async def get_default(self, ctx: Context[Any]) -> Any:
        """Return the default. A callable default receives the context."""
        if not callable(self.default):
            return self.default
        value = self.default(ctx)
        return await value if inspect.isawaitable(value) else value


class _ParameterOptions:
    def __init__(self, **options: Any) -> None:
        self.options = options

    def build(self, source: inspect.Parameter, annotation: Any) -> Parameter:
        options = dict(self.options)
        converter = options.pop("converter")
        chosen = annotation if converter is EMPTY else converter
        return Parameter(source.name, source.kind, annotation=chosen, **options)


def parameter(
    *,
    converter: Any = EMPTY,
    default: Any = EMPTY,
    description: str | None = None,
    displayed_default: str | None = None,
    displayed_name: str | None = None,
) -> Any:
    """Give a command parameter a converter, a default or texts for the help command.

    Use it as the default value of the parameter. A callable ``default`` receives the context.
    """
    return _ParameterOptions(
        converter=converter,
        default=default,
        description=description,
        displayed_default=displayed_default,
        displayed_name=displayed_name,
    )


param = parameter

Author = parameter(default=lambda ctx: ctx.author, displayed_default="<you>")
CurrentLane = parameter(default=lambda ctx: ctx.lane, displayed_default="<this lane>")


def _current_room(ctx: Context[Any]) -> Any:
    if ctx.room is None:
        raise NoPrivateMessage
    return ctx.room


CurrentRoom = parameter(default=_current_room, displayed_default="<this room>")


def read_parameters(callback: Callable[..., Any], *, skip: int) -> dict[str, Parameter]:
    """Return the parameters of a callback that the user fills in."""
    function = inspect.unwrap(callback)
    signature = _signature(callback)
    found = list(signature.parameters.values())
    if len(found) < skip:
        raise ClientException(f"The callback of {callback.__name__!r} needs a ctx parameter.")
    return {item.name: _read_parameter(item, function) for item in found[skip:]}


def _signature(callback: Callable[..., Any]) -> inspect.Signature:
    if sys.version_info >= (3, 14):
        return inspect.signature(callback, annotation_format=Format.FORWARDREF)
    return inspect.signature(callback)


def _read_parameter(source: inspect.Parameter, function: Any) -> Parameter:
    if source.kind is source.VAR_KEYWORD:
        raise TypeError(f"A command cannot have a **{source.name} parameter.")
    annotation = source.annotation
    if annotation is not EMPTY:
        holder = SimpleNamespace(__annotations__={source.name: annotation})
        namespace = getattr(function, "__globals__", {})
        annotation = get_type_hints(holder, globalns=namespace, include_extras=True)[source.name]
    if isinstance(source.default, _ParameterOptions):
        return source.default.build(source, annotation)
    return Parameter(source.name, source.kind, default=source.default, annotation=annotation)
