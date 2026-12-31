from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from typing import Any, NamedTuple, Self

from .color import Color
from .payload import Payload, optional_str

__all__ = ("Embed", "EmbedAuthor", "EmbedField", "EmbedFooter", "EmbedMedia")


class EmbedField(NamedTuple):
    """A field of an embed."""

    name: str
    value: str
    inline: bool = True


class EmbedAuthor(NamedTuple):
    """The author line of an embed."""

    name: str | None = None
    url: str | None = None
    icon_url: str | None = None


class EmbedFooter(NamedTuple):
    """The footer of an embed."""

    text: str | None = None
    icon_url: str | None = None


class EmbedMedia(NamedTuple):
    """The image or the thumbnail of an embed."""

    url: str | None = None


class Embed:
    """A rich block in a message. The ``set_`` and ``add_`` methods return the embed, so calls can chain."""

    def __init__(
        self,
        *,
        title: object = None,
        description: object = None,
        url: object = None,
        color: int | Color | None = None,
        colour: int | Color | None = None,
        timestamp: datetime | None = None,
    ) -> None:
        self.title = _text(title)
        self.description = _text(description)
        self.url = _text(url)
        self.color = color if color is not None else colour
        self.timestamp = timestamp
        self._author = EmbedAuthor()
        self._footer = EmbedFooter()
        self._image = EmbedMedia()
        self._thumbnail = EmbedMedia()
        self._fields: list[EmbedField] = []

    @property
    def color(self) -> Color | None:
        """The color of the embed."""
        return self._color

    @color.setter
    def color(self, value: int | Color | None) -> None:
        self._color = value if value is None or isinstance(value, Color) else Color(value)

    colour = color

    @property
    def timestamp(self) -> datetime | None:
        """The time in the footer. A time without a time zone counts as local time."""
        return self._timestamp

    @timestamp.setter
    def timestamp(self, value: datetime | None) -> None:
        if value is not None and not isinstance(value, datetime):
            raise TypeError(f"timestamp must be a datetime, not {type(value).__name__}.")
        self._timestamp = value.astimezone() if value is not None and value.tzinfo is None else value

    @property
    def author(self) -> EmbedAuthor:
        """The author line. Each missing part is ``None``."""
        return self._author

    def set_author(self, *, name: object, url: object = None, icon_url: object = None) -> Self:
        """Set the author line."""
        self._author = EmbedAuthor(str(name), _text(url), _text(icon_url))
        return self

    def remove_author(self) -> Self:
        """Remove the author line."""
        self._author = EmbedAuthor()
        return self

    @property
    def footer(self) -> EmbedFooter:
        """The footer. Each missing part is ``None``."""
        return self._footer

    def set_footer(self, *, text: object = None, icon_url: object = None) -> Self:
        """Set the footer."""
        self._footer = EmbedFooter(_text(text), _text(icon_url))
        return self

    def remove_footer(self) -> Self:
        """Remove the footer."""
        self._footer = EmbedFooter()
        return self

    @property
    def image(self) -> EmbedMedia:
        """The large image."""
        return self._image

    def set_image(self, *, url: object) -> Self:
        """Set the large image. ``attachment://name.png`` shows a file of the same message."""
        self._image = EmbedMedia(_text(url))
        return self

    @property
    def thumbnail(self) -> EmbedMedia:
        """The small image."""
        return self._thumbnail

    def set_thumbnail(self, *, url: object) -> Self:
        """Set the small image. ``attachment://name.png`` shows a file of the same message."""
        self._thumbnail = EmbedMedia(_text(url))
        return self

    @property
    def fields(self) -> list[EmbedField]:
        """A copy of the list of fields."""
        return list(self._fields)

    def add_field(self, *, name: object, value: object, inline: bool = True) -> Self:
        """Add a field at the end."""
        return self.insert_field_at(len(self._fields), name=name, value=value, inline=inline)

    def insert_field_at(self, index: int, *, name: object, value: object, inline: bool = True) -> Self:
        """Insert a field before ``index``."""
        self._fields.insert(index, EmbedField(str(name), str(value), inline))
        return self

    def set_field_at(self, index: int, *, name: object, value: object, inline: bool = True) -> Self:
        """Replace the field at ``index``. An unknown index raises :exc:`IndexError`."""
        self._fields[index] = EmbedField(str(name), str(value), inline)
        return self

    def remove_field(self, index: int) -> Self:
        """Remove the field at ``index``. An unknown index raises :exc:`IndexError`."""
        del self._fields[index]
        return self

    def clear_fields(self) -> Self:
        """Remove every field."""
        self._fields.clear()
        return self

    def copy(self) -> Self:
        """Return an independent copy."""
        duplicate = copy.copy(self)
        duplicate._fields = list(self._fields)
        return duplicate

    def to_dict(self) -> dict[str, Any]:
        """Return the embed in the format of the Veiled API."""
        data = {
            "title": self.title,
            "description": self.description,
            "url": self.url,
            "color": None if self.color is None else self.color.value,
            "timestamp": self.timestamp and _format_time(self.timestamp),
            "author": _present(self._author._asdict()),
            "footer": _present(self._footer._asdict()),
            "image": _present(self._image._asdict()),
            "thumbnail": _present(self._thumbnail._asdict()),
            "fields": [field._asdict() for field in self._fields],
        }
        return {key: value for key, value in data.items() if value is not None and value not in ({}, [])}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Create an embed from the format of :meth:`to_dict`."""
        time = data.get("timestamp")
        embed = cls(
            title=data.get("title"),
            description=data.get("description"),
            url=data.get("url"),
            color=data.get("color"),
            timestamp=datetime.fromisoformat(time) if time else None,
        )
        author, footer = data.get("author") or {}, data.get("footer") or {}
        embed._author = EmbedAuthor(author.get("name"), author.get("url"), author.get("icon_url"))
        embed._footer = EmbedFooter(footer.get("text"), footer.get("icon_url"))
        embed._image = EmbedMedia((data.get("image") or {}).get("url"))
        embed._thumbnail = EmbedMedia((data.get("thumbnail") or {}).get("url"))
        for field in data.get("fields") or ():
            embed.add_field(name=field["name"], value=field["value"], inline=field.get("inline", False))
        return embed

    def __len__(self) -> int:
        parts = [self.title, self.description, self._author.name, self._footer.text]
        parts += [text for field in self._fields for text in (field.name, field.value)]
        return sum(len(part) for part in parts if part)

    def __bool__(self) -> bool:
        return bool(self.to_dict())

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Embed) and other.to_dict() == self.to_dict()

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"<Embed title={self.title!r}>"


def read_embed(data: Payload) -> Embed:
    """Read the flat embed format of received messages."""

    def text(key: str) -> str | None:
        return optional_str(data, key) or None

    color = text("color")
    found = data.get("fields") or ()
    fields = [
        field for field in (json.loads(found) if isinstance(found, str) else found) if isinstance(field, dict)
    ]
    return Embed.from_dict(
        {
            "title": text("title"),
            "description": text("description"),
            "url": text("url"),
            "color": Color.from_str(color) if color else None,
            "timestamp": text("timestamp"),
            "author": {
                "name": text("authorName"),
                "url": text("authorUrl"),
                "icon_url": text("authorIconUrl"),
            },
            "footer": {"text": text("footerText"), "icon_url": text("footerIconUrl")},
            "image": {"url": text("imageUrl")},
            "thumbnail": {"url": text("thumbnailUrl")},
            "fields": [{"name": "", "value": "", **field} for field in fields],
        }
    )


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _present(parts: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in parts.items() if value is not None}


def _format_time(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
