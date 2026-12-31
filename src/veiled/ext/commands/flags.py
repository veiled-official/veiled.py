from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from types import NoneType
from typing import TYPE_CHECKING, Any, ClassVar, Self, get_args, get_origin, get_type_hints

from ...utils import MISSING
from .converter import is_optional, run_converters
from .errors import (
    BadFlagArgument,
    CommandError,
    MissingFlagArgument,
    MissingRequiredFlag,
    TooManyFlags,
)
from .parameters import Parameter
from .view import StringView

if TYPE_CHECKING:
    from .context import Context

__all__ = ("Flag", "FlagConverter", "flag")


@dataclass
class Flag:
    """One flag of a :class:`FlagConverter`. Create it with :func:`flag`."""

    name: str = MISSING
    aliases: list[str] = field(default_factory=list)
    attribute: str = MISSING
    annotation: Any = MISSING
    default: Any = MISSING
    max_args: int = MISSING
    override: bool = MISSING
    description: str | None = None

    @property
    def required(self) -> bool:
        """Whether the user must give the flag."""
        return self.default is MISSING

    def _complete(self, attribute: str, annotation: Any) -> None:
        self.attribute = attribute
        if self.name is MISSING:
            self.name = attribute
        if self.annotation is MISSING:
            self.annotation = annotation
        if self.default is MISSING and is_optional(self.annotation):
            self.default = None
        if self.max_args is MISSING:
            self.max_args = -1 if _collection(self.annotation) in (list, dict) else 1
        if self.override is MISSING:
            self.override = False


def flag(
    *,
    name: str = MISSING,
    aliases: list[str] = MISSING,
    default: Any = MISSING,
    max_args: int = MISSING,
    override: bool = MISSING,
    converter: Any = MISSING,
    description: str | None = None,
) -> Any:
    """Set the name, the default or the limits of a flag.

    ``max_args`` limits the values, and -1 removes the limit. With ``override`` the last value wins
    instead of :exc:`TooManyFlags`. A callable ``default`` receives the context.
    """
    return Flag(
        name=name,
        aliases=[] if aliases is MISSING else list(aliases),
        default=default,
        max_args=max_args,
        override=override,
        annotation=converter,
        description=description,
    )


class FlagConverter:
    """Reads ``name: value`` pairs. Declare each flag as an annotated class attribute.

    Class options: ``case_insensitive``, ``prefix`` and ``delimiter``. With ``prefix="--"`` and
    ``delimiter=" "`` the user types ``--name value``.
    """

    _flags: ClassVar[dict[str, Flag]] = {}
    _lookup: ClassVar[dict[str, Flag]] = {}
    _pattern: ClassVar[re.Pattern[str]]
    _prefix: ClassVar[str] = ""
    _delimiter: ClassVar[str] = ":"
    _case_insensitive: ClassVar[bool] = False

    def __init_subclass__(
        cls, *, case_insensitive: bool = MISSING, prefix: str = MISSING, delimiter: str = MISSING
    ) -> None:
        super().__init_subclass__()
        cls._case_insensitive = cls._case_insensitive if case_insensitive is MISSING else case_insensitive
        cls._prefix = cls._prefix if prefix is MISSING else prefix
        cls._delimiter = cls._delimiter if delimiter is MISSING else delimiter
        cls._flags = {item.name: item for item in _read_flags(cls)}
        cls._lookup = {}
        for item in cls._flags.values():
            for name in (item.name, *item.aliases):
                key = name.casefold() if cls._case_insensitive else name
                if (
                    not name
                    or re.search(r"[\s\\]", name)
                    or (cls._delimiter.strip() and cls._delimiter in name)
                ):
                    raise TypeError(f"{name!r} is not a possible flag name.")
                if key in cls._lookup:
                    raise TypeError(f"The flag name {name!r} is used twice.")
                cls._lookup[key] = item
        names = "|".join(re.escape(name) for name in sorted(cls._lookup, key=len, reverse=True))
        end = re.escape(cls._delimiter) if cls._delimiter.strip() else r"(?=\s|$)"
        cls._pattern = re.compile(
            rf"(?<!\S){re.escape(cls._prefix)}(?P<flag>{names}){end}",
            re.IGNORECASE if cls._case_insensitive else 0,
        )

    @classmethod
    def get_flags(cls) -> dict[str, Flag]:
        """Return the flags by name."""
        return dict(cls._flags)

    @classmethod
    def _can_be_empty(cls) -> bool:
        return all(not item.required for item in cls._flags.values())

    @classmethod
    async def convert(cls, ctx: Context[Any], argument: str) -> Self:
        """Convert the text of the user to an instance with one attribute for each flag."""
        given = cls._split(argument)
        instance = cls.__new__(cls)
        for item in cls._flags.values():
            values = given.get(item.name)
            if values is None:
                if item.required:
                    raise MissingRequiredFlag(item)
                value = item.default(ctx) if callable(item.default) else item.default
            else:
                value = await _convert_flag(ctx, item, _limit(item, values))
            setattr(instance, item.attribute, value)
        return instance

    @classmethod
    def _split(cls, argument: str) -> dict[str, list[str]]:
        found = list(cls._pattern.finditer(argument)) if cls._flags else []
        given: dict[str, list[str]] = {}
        for index, match in enumerate(found):
            end = found[index + 1].start() if index + 1 < len(found) else len(argument)
            key = match["flag"].casefold() if cls._case_insensitive else match["flag"]
            item = cls._lookup[key]
            value = argument[match.end() : end].strip()
            if not value:
                raise MissingFlagArgument(item)
            given.setdefault(item.name, []).append(value)
        return given

    def __iter__(self) -> Iterator[tuple[str, Any]]:
        for item in self._flags.values():
            yield item.name, getattr(self, item.attribute)

    def __repr__(self) -> str:
        values = " ".join(
            f"{item.attribute}={getattr(self, item.attribute)!r}" for item in self._flags.values()
        )
        return f"<{type(self).__name__} {values}>"


def _read_flags(cls: type[FlagConverter]) -> Iterator[Flag]:
    for attribute, annotation in get_type_hints(cls, include_extras=True).items():
        if attribute.startswith("_"):
            continue
        value = next((vars(base)[attribute] for base in cls.__mro__ if attribute in vars(base)), MISSING)
        item = replace(value) if isinstance(value, Flag) else Flag(default=value)
        item._complete(attribute, annotation)
        yield item


def _limit(item: Flag, values: list[str]) -> list[str]:
    if 0 < item.max_args < len(values):
        if not item.override:
            raise TooManyFlags(item, values)
        return values[-item.max_args :]
    return values


def _without_none(annotation: Any) -> Any:
    choices = [item for item in get_args(annotation) if item is not NoneType]
    return choices[0] if is_optional(annotation) and len(choices) == 1 else annotation


def _collection(annotation: Any) -> type | None:
    annotation = _without_none(annotation)
    origin = get_origin(annotation) or annotation
    return next((kind for kind in (list, tuple, dict) if origin is kind), None)


async def _convert_flag(ctx: Context[Any], item: Flag, values: list[str]) -> Any:
    collection = _collection(item.annotation)
    if collection is None:
        return await _convert_value(ctx, item, item.annotation, values[-1])
    kinds = get_args(_without_none(item.annotation))
    if collection is dict:
        return dict([await _convert_words(ctx, item, kinds, value) for value in values])
    if collection is list:
        return [await _convert_value(ctx, item, kinds[0] if kinds else str, value) for value in values]
    text = " ".join(values)
    if len(kinds) == 2 and kinds[1] is Ellipsis:
        kinds = (kinds[0],) * len(_words(text))
    return await _convert_words(ctx, item, kinds, text)


async def _convert_words(ctx: Context[Any], item: Flag, kinds: tuple[Any, ...], text: str) -> tuple[Any, ...]:
    words = _words(text)
    if len(words) != len(kinds):
        error = ValueError(f"expected {len(kinds)} values but received {len(words)}")
        raise BadFlagArgument(item, text, error)
    return tuple(
        [await _convert_value(ctx, item, kind, word) for kind, word in zip(kinds, words, strict=True)]
    )


async def _convert_value(ctx: Context[Any], item: Flag, kind: Any, value: str) -> Any:
    param = Parameter(item.attribute, Parameter.KEYWORD_ONLY, annotation=kind)
    try:
        return await run_converters(ctx, kind, value, param)
    except CommandError as error:
        raise BadFlagArgument(item, value, error) from error


def _words(text: str) -> list[str]:
    view = StringView(text)
    words = []
    view.skip_ws()
    while not view.eof:
        words.append(view.get_quoted_word())
        view.skip_ws()
    return words
