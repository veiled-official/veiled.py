from __future__ import annotations

from typing import Self

__all__ = ("Color", "Colour")


class Color:
    """An RGB color. ``value`` is the number, such as ``0xFF0000``."""

    def __init__(self, value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"A color must be an int, not {type(value).__name__}.")
        if not 0 <= value <= 0xFFFFFF:
            raise ValueError("A color must be between 0 and 0xFFFFFF.")
        self.value = value

    @classmethod
    def from_rgb(cls, r: int, g: int, b: int) -> Self:
        """Create a color from its red, green and blue parts, each from 0 to 255."""
        if not all(0 <= part <= 255 for part in (r, g, b)):
            raise ValueError("Each part of a color must be between 0 and 255.")
        return cls((r << 16) + (g << 8) + b)

    @classmethod
    def from_str(cls, value: str) -> Self:
        """Create a color from a hexadecimal text such as ``#ff0000``."""
        digits = value.removeprefix("#").removeprefix("0x")
        if len(digits) != 6:
            raise ValueError(f"{value!r} is not a color such as #ff0000.")
        return cls(int(digits, 16))

    def to_rgb(self) -> tuple[int, int, int]:
        """Return the red, green and blue parts."""
        return (self.value >> 16, self.value >> 8 & 0xFF, self.value & 0xFF)

    @classmethod
    def default(cls) -> Self:
        """Return the color with the value 0."""
        return cls(0)

    @classmethod
    def red(cls) -> Self:
        """Return ``0xE74C3C``."""
        return cls(0xE74C3C)

    @classmethod
    def orange(cls) -> Self:
        """Return ``0xE67E22``."""
        return cls(0xE67E22)

    @classmethod
    def gold(cls) -> Self:
        """Return ``0xF1C40F``."""
        return cls(0xF1C40F)

    @classmethod
    def green(cls) -> Self:
        """Return ``0x2ECC71``."""
        return cls(0x2ECC71)

    @classmethod
    def teal(cls) -> Self:
        """Return ``0x1ABC9C``."""
        return cls(0x1ABC9C)

    @classmethod
    def blue(cls) -> Self:
        """Return ``0x3498DB``."""
        return cls(0x3498DB)

    @classmethod
    def purple(cls) -> Self:
        """Return ``0x9B59B6``."""
        return cls(0x9B59B6)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Color) and other.value == self.value

    def __hash__(self) -> int:
        return hash(self.value)

    def __int__(self) -> int:
        return self.value

    def __str__(self) -> str:
        return f"#{self.value:06x}"

    def __repr__(self) -> str:
        return f"<Color value={self.value}>"


Colour = Color
