from __future__ import annotations

import inspect
from collections.abc import Callable
from types import NoneType, UnionType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Literal,
    Protocol,
    TypeVar,
    Union,
    get_args,
    get_origin,
    runtime_checkable,
)

from .errors import (
    BadArgument,
    BadBoolArgument,
    BadLiteralArgument,
    BadUnionArgument,
    CommandError,
    ConversionError,
    RangeError,
)

if TYPE_CHECKING:
    from .context import Context
    from .parameters import Parameter

__all__ = ("Converter", "Greedy", "Range", "run_converters")

T = TypeVar("T")
T_co = TypeVar("T_co", covariant=True)

TRUE_WORDS = frozenset(("yes", "y", "true", "t", "1", "enable", "on"))
FALSE_WORDS = frozenset(("no", "n", "false", "f", "0", "disable", "off"))

MODEL_CONVERTERS: dict[type, type[Converter[Any]]] = {}


@runtime_checkable
class Converter(Protocol[T_co]):
    """Base class of a converter that needs the :class:`Context`. Override :meth:`convert`."""

    async def convert(self, ctx: Context[Any], argument: str) -> T_co:
        """Convert the argument. Raise :exc:`BadArgument` when it does not fit."""
        raise NotImplementedError("A converter must override convert().")


class Greedy(list[T]):
    """Converts as many arguments as possible into a list: ``Greedy[int]``."""

    def __init__(self, *, converter: Any) -> None:
        super().__init__()
        self.converter = converter

    def __class_getitem__(cls, converter: Any) -> Any:
        if isinstance(converter, tuple):
            raise TypeError("Greedy takes one converter.")
        if converter in (str, None, NoneType) or isinstance(converter, Greedy) or is_optional(converter):
            raise TypeError(f"Greedy[{getattr(converter, '__name__', converter)}] is not possible.")
        if not callable(converter) and not isinstance(converter, Converter) and get_origin(converter) is None:
            raise TypeError("Greedy takes a type or a converter.")
        return cls(converter=converter)

    def __repr__(self) -> str:
        return f"Greedy[{getattr(self.converter, '__name__', self.converter)}]"


if TYPE_CHECKING:
    from typing import Annotated as Range
else:

    class Range:
        """Limits a number, or the length of a text: ``Range[int, 1, 10]``. ``None`` removes a limit."""

        def __init__(self, annotation: Any, minimum: Any, maximum: Any) -> None:
            self.annotation = annotation
            self.min = minimum
            self.max = maximum

        def __class_getitem__(cls, values: Any) -> Range:
            if not isinstance(values, tuple) or len(values) not in (2, 3):
                raise TypeError("Range takes a type, a minimum and a maximum.")
            annotation, minimum, maximum = values if len(values) == 3 else (values[0], None, values[1])
            if annotation not in (int, float, str):
                raise TypeError("Range takes int, float or str.")
            if minimum is None and maximum is None:
                raise TypeError("Range needs a minimum or a maximum.")
            if minimum is not None and maximum is not None and minimum > maximum:
                raise TypeError("The minimum of a Range is larger than its maximum.")
            return cls(annotation, minimum, maximum)

        async def convert(self, ctx: Context[Any], argument: str) -> Any:
            """Convert the argument and check the limits."""
            value = await _convert_plain(ctx, self.annotation, argument)
            size = len(value) if isinstance(value, str) else value
            inside = (self.min is None or size >= self.min) and (self.max is None or size <= self.max)
            if not inside:
                raise RangeError(value, self.min, self.max)
            return value

        def __repr__(self) -> str:
            return f"Range[{self.annotation.__name__}, {self.min}, {self.max}]"


def is_union(converter: Any) -> bool:
    return get_origin(converter) in (Union, UnionType)


def is_optional(converter: Any) -> bool:
    return is_union(converter) and NoneType in get_args(converter)


def unwrap_annotated(converter: Any) -> Any:
    return get_args(converter)[1] if get_origin(converter) is Annotated else converter


async def run_converters(ctx: Context[Any], converter: Any, argument: str, param: Parameter) -> Any:
    """Convert one argument the same way as a command does."""
    converter = unwrap_annotated(converter)
    if is_union(converter):
        return await _convert_union(ctx, converter, argument, param)
    if get_origin(converter) is Literal:
        return await _convert_literal(ctx, converter, argument, param)
    return await _convert_plain(ctx, converter, argument)


async def _convert_union(ctx: Context[Any], converter: Any, argument: str, param: Parameter) -> Any:
    errors: list[CommandError] = []
    choices = get_args(converter)
    for choice in choices:
        if choice is NoneType:
            continue
        try:
            return await run_converters(ctx, choice, argument, param)
        except CommandError as error:
            errors.append(error)
    if NoneType in choices and param.kind is not param.VAR_POSITIONAL:
        ctx.view.undo()
        return None if param.required else await param.get_default(ctx)
    raise BadUnionArgument(param, [item for item in choices if item is not NoneType], errors)


async def _convert_literal(ctx: Context[Any], converter: Any, argument: str, param: Parameter) -> Any:
    errors: list[CommandError] = []
    converted: dict[type, Any] = {}
    literals = get_args(converter)
    for literal in literals:
        kind = type(literal)
        if kind not in converted:
            try:
                converted[kind] = await _convert_plain(ctx, kind, argument)
            except CommandError as error:
                errors.append(error)
                converted[kind] = None
        if converted[kind] is not None and converted[kind] == literal:
            return literal
    raise BadLiteralArgument(param, literals, errors, argument)


async def _convert_plain(ctx: Context[Any], converter: Any, argument: str) -> Any:
    if converter is bool:
        return _convert_bool(argument)
    if converter is str:
        return argument
    if isinstance(converter, type):
        converter = MODEL_CONVERTERS.get(converter, converter)
    convert = _find_convert(converter)
    try:
        if convert is not None:
            return await convert(ctx, argument)
        value = converter(argument)
        return await value if inspect.isawaitable(value) else value
    except CommandError:
        raise
    except Exception as error:
        if convert is not None:
            raise ConversionError(converter, error) from error
        name = getattr(converter, "__name__", None) or type(converter).__name__
        raise BadArgument(f'Converting to "{name}" failed for parameter "{_parameter_name(ctx)}".') from error


def _find_convert(converter: Any) -> Callable[..., Any] | None:
    if isinstance(converter, type):
        if issubclass(converter, Converter) and not inspect.ismethod(converter.convert):
            return converter().convert
        method = getattr(converter, "convert", None)
        return method if inspect.ismethod(method) else None
    return converter.convert if isinstance(converter, Converter) else None


def _parameter_name(ctx: Context[Any]) -> str:
    return ctx.current_parameter.name if ctx.current_parameter else "argument"


def _convert_bool(argument: str) -> bool:
    word = argument.lower()
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    raise BadBoolArgument(word)
