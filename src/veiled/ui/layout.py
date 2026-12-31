from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..color import Color
from ..components import MediaGalleryItem, present, read_media
from ..enums import ComponentType, SeparatorSpacing
from ..payload import Payload
from .action_row import ActionRow
from .holder import ItemHolder
from .item import Item, V_co

__all__ = (
    "Container",
    "File",
    "MediaGallery",
    "Section",
    "Separator",
    "TextDisplay",
    "Thumbnail",
)


class TextDisplay(Item[V_co]):
    """A text with Markdown."""

    type = ComponentType.text_display

    def __init__(self, content: str) -> None:
        super().__init__()
        self.content = str(content)

    def to_component_dict(self) -> Payload:
        """Return the text in the format of the Veiled API."""
        return {"type": self.type.value, "content": self.content}


class Thumbnail(Item[V_co]):
    """A small image next to a :class:`Section`."""

    type = ComponentType.thumbnail

    def __init__(self, media: Any, *, description: str | None = None, spoiler: bool = False) -> None:
        super().__init__()
        self.media = read_media(media)
        self.description = description
        self.spoiler = spoiler

    def to_component_dict(self) -> Payload:
        """Return the image in the format of the Veiled API."""
        return present(
            type=self.type.value,
            media={"url": self.media.url},
            description=self.description,
            spoiler=self.spoiler or None,
        )


class MediaGallery(Item[V_co]):
    """Up to ten images."""

    type = ComponentType.media_gallery

    def __init__(self, *items: MediaGalleryItem) -> None:
        super().__init__()
        self.items = list(items)

    def add_item(self, *, media: Any, description: str | None = None, spoiler: bool = False) -> None:
        """Add an image."""
        self.items.append(MediaGalleryItem(media, description=description, spoiler=spoiler))

    def to_component_dict(self) -> Payload:
        """Return the gallery in the format of the Veiled API."""
        return {"type": self.type.value, "items": [item.to_dict() for item in self.items]}


class File(Item[V_co]):
    """A file of the same message. ``media`` is a :class:`veiled.File` or an ``attachment://`` address."""

    type = ComponentType.file

    def __init__(self, media: Any, *, spoiler: bool = False) -> None:
        super().__init__()
        self.media = read_media(media)
        self.spoiler = spoiler

    def to_component_dict(self) -> Payload:
        """Return the file in the format of the Veiled API."""
        return present(type=self.type.value, file={"url": self.media.url}, spoiler=self.spoiler or None)


class Separator(Item[V_co]):
    """A space or a line between two items."""

    type = ComponentType.separator

    def __init__(self, *, visible: bool = True, spacing: SeparatorSpacing = SeparatorSpacing.small) -> None:
        super().__init__()
        self.visible = visible
        self.spacing = spacing

    def to_component_dict(self) -> Payload:
        """Return the separator in the format of the Veiled API."""
        return {"type": self.type.value, "divider": self.visible, "spacing": self.spacing.value}


class Section(ItemHolder, Item[V_co]):
    """One to three texts with a button or an image next to them."""

    type = ComponentType.section

    def __init__(self, *children: TextDisplay[Any] | str, accessory: Item[Any]) -> None:
        super().__init__()
        self._items = []
        self.accessory = accessory
        self._adopt_members()
        for child in children:
            self.add_item(child)

    @property
    def accessory(self) -> Item[Any]:
        """The button or the image."""
        return self._accessory

    @accessory.setter
    def accessory(self, value: Item[Any]) -> None:
        if value._width != 1 and not isinstance(value, Thumbnail):
            raise TypeError("The accessory must be a Button or a Thumbnail.")
        self._accessory = value
        value._parent = self

    def add_item(self, item: Item[Any] | str) -> Section[V_co]:
        """Add a text and return this object."""
        return super().add_item(TextDisplay(item) if isinstance(item, str) else item)

    def _accept(self, item: Item[Any]) -> None:
        if not isinstance(item, TextDisplay):
            raise TypeError(f"A Section cannot hold a {type(item).__name__}.")

    def _swap(self, old: Item[Any], new: Item[Any]) -> None:
        self.accessory = new

    def _nested(self) -> list[Item[Any]]:
        return [*self._items, self._accessory]

    def to_component_dict(self) -> Payload:
        """Return the section in the format of the Veiled API."""
        return {
            "type": self.type.value,
            "components": [item.to_component_dict() for item in self._items],
            "accessory": self._accessory.to_component_dict(),
        }


class Container(ItemHolder, Item[V_co]):
    """A box around up to ten items, with an optional color."""

    type = ComponentType.container

    def __init__(
        self,
        *children: Item[Any],
        accent_color: int | Color | None = None,
        accent_colour: int | Color | None = None,
        spoiler: bool = False,
    ) -> None:
        super().__init__()
        self._items = []
        self.accent_color = accent_color if accent_color is not None else accent_colour
        self.spoiler = spoiler
        self._adopt_members()
        for child in children:
            self.add_item(child)

    def _accept(self, item: Item[Any]) -> None:
        if not isinstance(item, CONTAINER_ITEMS):
            raise TypeError(f"A Container cannot hold a {type(item).__name__}. Buttons go in an ActionRow.")

    def _nested(self) -> list[Item[Any]]:
        return self.children

    def to_component_dict(self) -> Payload:
        """Return the container in the format of the Veiled API."""
        color = self.accent_color
        return present(
            type=self.type.value,
            components=[item.to_component_dict() for item in self._items],
            accent_color=color.value if isinstance(color, Color) else color,
            spoiler=self.spoiler or None,
        )


CONTAINER_ITEMS = (ActionRow, File, MediaGallery, Section, Separator, TextDisplay)
LAYOUT_ITEMS: Sequence[type[Item[Any]]] = (*CONTAINER_ITEMS, Container)
