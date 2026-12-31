from __future__ import annotations

from collections.abc import Iterator
from typing import Any, ClassVar, Self, overload


class Flag:
    """A named bit that reads and writes as a ``bool``."""

    def __init__(self, bit: int) -> None:
        self.bit = bit

    @overload
    def __get__(self, instance: None, owner: type[Flags]) -> Self: ...

    @overload
    def __get__(self, instance: Flags, owner: type[Flags]) -> bool: ...

    def __get__(self, instance: Flags | None, owner: type[Flags]) -> Self | bool:
        return self if instance is None else instance.value & self.bit == self.bit

    def __set__(self, instance: Flags, enabled: bool) -> None:
        if not isinstance(enabled, bool):
            raise TypeError(f"A flag must be a bool, not {type(enabled).__name__}.")
        instance.value = instance.value | self.bit if enabled else instance.value & ~self.bit


class Flags:
    """Base class of :class:`Intents` and :class:`Permissions`."""

    FLAGS: ClassVar[dict[str, int]] = {}
    value: int

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls.FLAGS = {name: item.bit for name, item in vars(cls).items() if isinstance(item, Flag)}

    def __init__(self, value: int = 0, **flags: bool) -> None:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise TypeError(f"{type(self).__name__} needs a non-negative integer.")
        self.value = value
        self.update(**flags)

    def update(self, **flags: bool) -> None:
        """Set several flags by name."""
        unknown = flags.keys() - self.FLAGS.keys()
        if unknown:
            raise TypeError(f"Unknown {type(self).__name__} flags: {', '.join(sorted(unknown))}.")
        for name, enabled in flags.items():
            setattr(self, name, enabled)

    @classmethod
    def none(cls) -> Self:
        """Return an instance with every flag disabled."""
        return cls(0)

    @classmethod
    def all(cls) -> Self:
        """Return an instance with every known flag enabled."""
        return cls(sum(cls.FLAGS.values()))

    def __iter__(self) -> Iterator[tuple[str, bool]]:
        return ((name, bool(self.value & bit)) for name, bit in self.FLAGS.items())

    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.value == self.value

    def __hash__(self) -> int:
        return hash(self.value)

    def __or__(self, other: Self) -> Self:
        return type(self)(self.value | other.value)

    def __and__(self, other: Self) -> Self:
        return type(self)(self.value & other.value)

    def __xor__(self, other: Self) -> Self:
        return type(self)(self.value ^ other.value)

    def __invert__(self) -> Self:
        return type(self)(type(self).all().value & ~self.value)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} value={self.value}>"
