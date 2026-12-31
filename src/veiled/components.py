from __future__ import annotations

from typing import Any

from .emoji import PartialEmoji
from .payload import Payload, optional_str, read_object, read_str

__all__ = ("MediaGalleryItem", "SelectOption", "UnfurledMediaItem")


class SelectOption:
    """An option of a :class:`veiled.ui.Select`. ``value`` defaults to the label."""

    def __init__(
        self,
        *,
        label: str,
        value: str | None = None,
        description: str | None = None,
        emoji: str | PartialEmoji | None = None,
        default: bool = False,
    ) -> None:
        self.label = str(label)
        self.value = self.label if value is None else str(value)
        self.description = description
        self.emoji = read_emoji(emoji)
        self.default = default

    def to_dict(self) -> Payload:
        """Return the option in the format of the Veiled API."""
        return present(
            label=self.label,
            value=self.value,
            description=self.description,
            emoji=emoji_body(self.emoji),
            default=self.default or None,
        )

    @classmethod
    def from_dict(cls, data: Payload) -> SelectOption:
        """Create an option from the format of :meth:`to_dict`."""
        return cls(
            label=read_str(data, "label"),
            value=read_str(data, "value"),
            description=optional_str(data, "description"),
            emoji=emoji_from(data),
            default=data.get("default") is True,
        )

    def __str__(self) -> str:
        return self.label

    def __repr__(self) -> str:
        return f"<SelectOption label={self.label!r} value={self.value!r}>"


class UnfurledMediaItem:
    """The address of an image or a file. ``attachment://name.png`` shows a file of the same message."""

    def __init__(self, url: str) -> None:
        self.url = url

    def __repr__(self) -> str:
        return f"<UnfurledMediaItem url={self.url!r}>"


class MediaGalleryItem:
    """An image in a :class:`veiled.ui.MediaGallery`."""

    def __init__(self, media: Any, *, description: str | None = None, spoiler: bool = False) -> None:
        self.media = read_media(media)
        self.description = description
        self.spoiler = spoiler

    def to_dict(self) -> Payload:
        """Return the image in the format of the Veiled API."""
        return present(
            media={"url": self.media.url}, description=self.description, spoiler=self.spoiler or None
        )

    @classmethod
    def from_dict(cls, data: Payload) -> MediaGalleryItem:
        """Create an image from the format of :meth:`to_dict`."""
        return cls(
            read_str(read_object(data, "media"), "url"),
            description=optional_str(data, "description"),
            spoiler=data.get("spoiler") is True,
        )


def read_media(media: Any) -> UnfurledMediaItem:
    """Accept a URL, an :class:`UnfurledMediaItem` or a :class:`File`."""
    if isinstance(media, UnfurledMediaItem):
        return media
    url = media if isinstance(media, str) else getattr(media, "uri", None)
    if not isinstance(url, str):
        raise TypeError(f"media must be a URL or a File, not {type(media).__name__}.")
    return UnfurledMediaItem(url)


def read_emoji(value: str | PartialEmoji | None) -> PartialEmoji | None:
    return PartialEmoji.from_str(value) if isinstance(value, str) else value


def emoji_body(emoji: PartialEmoji | None) -> Payload | None:
    if emoji is None:
        return None
    if emoji.id is None:
        return {"name": emoji.name}
    return {"id": str(emoji.id), "name": emoji.name, "animated": emoji.animated}


def emoji_from(data: Payload) -> PartialEmoji | None:
    found = data.get("emoji")
    if not isinstance(found, dict):
        return None
    emoji_id = found.get("id")
    return PartialEmoji(
        name=optional_str(found, "name") or "",
        id=int(emoji_id) if emoji_id else None,
        animated=found.get("animated") is True,
    )


def present(**fields: Any) -> Payload:
    """Return the fields that have a value."""
    return {name: value for name, value in fields.items() if value is not None}
