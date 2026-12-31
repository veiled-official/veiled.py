from __future__ import annotations

import inspect
from enum import Enum
from types import NoneType, UnionType
from typing import TYPE_CHECKING, Any, Literal, Union, get_args, get_origin

from ..attachment import Attachment
from ..callables import maybe_await
from ..enums import AppCommandOptionType
from ..lane import CategoryLane, ForumLane, Lane, LaneType, StageLane, TextLane, VoiceLane
from ..member import Member
from ..messageable import PartialMessageable
from ..object import Object
from ..role import Role
from ..user import User
from .choice import Choice
from .errors import AppCommandError, TransformerError

if TYPE_CHECKING:
    from ..interactions import Interaction

__all__ = ("Range", "Transform", "Transformer")

PRIMITIVES: dict[Any, AppCommandOptionType] = {
    str: AppCommandOptionType.string,
    int: AppCommandOptionType.integer,
    float: AppCommandOptionType.number,
    bool: AppCommandOptionType.boolean,
}
MODELS: dict[Any, AppCommandOptionType] = {
    Role: AppCommandOptionType.role,
    Attachment: AppCommandOptionType.attachment,
}
LANES: dict[Any, list[LaneType]] = {
    Lane: [],
    TextLane: [LaneType.text],
    VoiceLane: [LaneType.voice],
    StageLane: [LaneType.stage],
    ForumLane: [LaneType.forum, LaneType.media],
    CategoryLane: [LaneType.category],
}
CHOICE_TYPES = frozenset(
    (AppCommandOptionType.string, AppCommandOptionType.integer, AppCommandOptionType.number)
)


class Transformer:
    """Converts the value of an option.

    Override :meth:`transform`, and :attr:`type` if the option is not a text. Use it as
    ``Transform[Result, MyTransformer]`` or directly as the annotation.
    """

    @property
    def type(self) -> AppCommandOptionType:
        """The type of the option."""
        return AppCommandOptionType.string

    @property
    def lane_types(self) -> list[LaneType]:
        """The types of lanes that the user can pick."""
        return []

    @property
    def min_value(self) -> int | float | None:
        """The lowest number, or the shortest length of a text."""
        return None

    @property
    def max_value(self) -> int | float | None:
        """The highest number, or the longest length of a text."""
        return None

    @property
    def choices(self) -> list[Choice[Any]] | None:
        """The fixed choices."""
        return None

    async def transform(self, interaction: Interaction[Any], value: Any, /) -> Any:
        """Convert the value."""
        raise NotImplementedError("A Transformer must override transform().")

    async def autocomplete(self, interaction: Interaction[Any], value: Any, /) -> list[Choice[Any]]:
        """Return the suggestions for the text that the user typed so far."""
        raise NotImplementedError

    def has_autocomplete(self) -> bool:
        """Return whether the class overrides :meth:`autocomplete`."""
        return type(self).autocomplete is not Transformer.autocomplete

    def __or__(self, other: Any) -> Any:
        return Union[self, other]  # noqa: UP007

    def __repr__(self) -> str:
        return f"<{type(self).__name__}>"


class ValueTransformer(Transformer):
    """Passes a value on, with optional limits and choices."""

    def __init__(
        self,
        option_type: AppCommandOptionType,
        *,
        minimum: float | None = None,
        maximum: float | None = None,
        choices: list[Choice[Any]] | None = None,
        lane_types: list[LaneType] | None = None,
        accepts: tuple[type, ...] = (),
    ) -> None:
        self._type = option_type
        self._minimum = minimum
        self._maximum = maximum
        self._choices = choices
        self._lane_types = lane_types or []
        self._accepts = accepts

    @property
    def type(self) -> AppCommandOptionType:
        return self._type

    @property
    def lane_types(self) -> list[LaneType]:
        return self._lane_types

    @property
    def min_value(self) -> int | float | None:
        return self._minimum

    @property
    def max_value(self) -> int | float | None:
        return self._maximum

    @property
    def choices(self) -> list[Choice[Any]] | None:
        return self._choices

    async def transform(self, interaction: Interaction[Any], value: Any, /) -> Any:
        if self._accepts and not isinstance(value, self._accepts):
            raise TransformerError(value, self.type, self)
        return value


class MemberTransformer(ValueTransformer):
    """Passes a member on. It loads a member that is not in the cache."""

    async def transform(self, interaction: Interaction[Any], value: Any, /) -> Any:
        if not isinstance(value, Member) and isinstance(value, Object) and interaction.room is not None:
            value = await interaction.room.fetch_member(value.id)
        return await super().transform(interaction, value)


class MappedTransformer(ValueTransformer):
    """Replaces the picked value with a Python object, such as a member of an ``Enum``."""

    def __init__(
        self, option_type: AppCommandOptionType, choices: list[Choice[Any]], results: dict[Any, Any]
    ) -> None:
        super().__init__(option_type, choices=choices)
        self._results = results

    async def transform(self, interaction: Interaction[Any], value: Any, /) -> Any:
        if value not in self._results:
            raise TransformerError(value, self.type, self)
        return self._results[value]


class InlineTransformer(Transformer):
    """Uses the ``transform`` class method of any class."""

    def __init__(self, owner: Any) -> None:
        self._owner = owner

    async def transform(self, interaction: Interaction[Any], value: Any, /) -> Any:
        return await maybe_await(self._owner.transform(interaction, value))


if TYPE_CHECKING:
    from typing import Annotated as Range
    from typing import Annotated as Transform
else:

    class Transform:
        """Converts an option with a :class:`Transformer`: ``Transform[Point, PointTransformer]``."""

        def __class_getitem__(cls, items: Any) -> Transformer:
            if not isinstance(items, tuple) or len(items) != 2:
                raise TypeError("Transform takes a result type and a Transformer.")
            transformer = _instance_of(items[1])
            if transformer is None:
                raise TypeError("The second value of Transform must be a Transformer.")
            return transformer

    class Range:
        """Limits a number, or the length of a text: ``Range[int, 1, 10]``. ``None`` removes a limit."""

        def __class_getitem__(cls, items: Any) -> Transformer:
            if not isinstance(items, tuple) or len(items) not in (2, 3):
                raise TypeError("Range takes a type, a minimum and a maximum.")
            kind, minimum, maximum = items if len(items) == 3 else (items[0], None, items[1])
            if kind not in (int, float, str):
                raise TypeError("Range takes int, float or str.")
            return range_transformer(kind, minimum, maximum)


def range_transformer(kind: type, minimum: Any, maximum: Any) -> Transformer:
    if minimum is None and maximum is None:
        raise TypeError("Range needs a minimum or a maximum.")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise TypeError("The minimum of a Range is larger than its maximum.")
    return ValueTransformer(PRIMITIVES[kind], minimum=minimum, maximum=maximum)


def split_optional(annotation: Any) -> tuple[Any, bool]:
    """Return the annotation without ``None``, and whether it allowed ``None``."""
    if get_origin(annotation) not in (Union, UnionType) or NoneType not in get_args(annotation):
        return annotation, False
    rest = tuple(item for item in get_args(annotation) if item is not NoneType)
    return rest[0] if len(rest) == 1 else Union[rest], True  # noqa: UP007


def find_transformer(annotation: Any) -> Transformer | None:
    """Return the transformer of an annotation, or ``None`` if there is none."""
    if (transformer := _instance_of(annotation)) is not None:
        return transformer
    origin = get_origin(annotation)
    if origin is Literal:
        return _from_literal(get_args(annotation))
    if origin in (Union, UnionType):
        return _from_models(get_args(annotation))
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return _from_enum(annotation)
    if origin is None and inspect.ismethod(getattr(annotation, "transform", None)):
        return InlineTransformer(annotation)
    return _from_models((annotation,))


async def run_transformer(transformer: Transformer, interaction: Interaction[Any], value: Any) -> Any:
    try:
        return await maybe_await(transformer.transform(interaction, value))
    except AppCommandError:
        raise
    except Exception as error:
        raise TransformerError(value, transformer.type, transformer) from error


def _instance_of(annotation: Any) -> Transformer | None:
    if isinstance(annotation, Transformer):
        return annotation
    if isinstance(annotation, type) and issubclass(annotation, Transformer):
        return annotation()
    return None


def _from_literal(values: tuple[Any, ...]) -> Transformer:
    kinds = {type(value) for value in values}
    option_type = PRIMITIVES.get(next(iter(kinds))) if len(kinds) == 1 else None
    if option_type not in CHOICE_TYPES:
        raise TypeError("The values of a Literal must all be str or all be int.")
    return ValueTransformer(option_type, choices=[Choice(name=str(item), value=item) for item in values])


def _from_enum(cls: type[Enum]) -> Transformer:
    members = list(cls)
    kinds = {type(member.value) for member in members}
    option_type = PRIMITIVES.get(next(iter(kinds))) if len(kinds) == 1 else None
    if option_type is None or option_type not in CHOICE_TYPES:
        names = [Choice(name=member.name, value=member.name) for member in members]
        return MappedTransformer(
            AppCommandOptionType.string, names, {member.name: member for member in members}
        )
    choices = [Choice(name=member.name, value=member.value) for member in members]
    return MappedTransformer(option_type, choices, {member.value: member for member in members})


def _from_models(kinds: tuple[Any, ...]) -> Transformer | None:
    if not all(isinstance(kind, type) for kind in kinds):
        return None
    if set(kinds) <= {User, Member}:
        transformer = MemberTransformer if kinds == (Member,) else ValueTransformer
        return transformer(AppCommandOptionType.user, accepts=kinds)
    if len(kinds) == 1 and kinds[0] in {**PRIMITIVES, **MODELS}:
        accepts = kinds if kinds[0] in MODELS else ()
        return ValueTransformer({**PRIMITIVES, **MODELS}[kinds[0]], accepts=accepts)
    if all(kind in LANES or kind is PartialMessageable for kind in kinds):
        found = [lane_type for kind in kinds for lane_type in LANES.get(kind, [])]
        every = Lane in kinds or PartialMessageable in kinds
        return ValueTransformer(AppCommandOptionType.lane, lane_types=[] if every else found, accepts=kinds)
    if Role in kinds and set(kinds) <= {User, Member, Role, Object} and len(kinds) > 1:
        return ValueTransformer(AppCommandOptionType.mentionable, accepts=kinds)
    return None
