from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..components import MediaGalleryItem, SelectOption, emoji_from
from ..enums import ButtonStyle, SeparatorSpacing
from ..errors import InvalidData
from ..lane_type import LANE_TYPE_NUMBERS
from ..object import Object
from ..payload import Payload, optional_int, optional_str, read_int, read_object, read_objects, read_str
from .action_row import ActionRow
from .button import Button
from .item import Item
from .layout import Container, File, MediaGallery, Section, Separator, TextDisplay, Thumbnail
from .select import BaseSelect, LaneSelect, MentionableSelect, RoleSelect, Select, UserSelect

SELECTS: dict[int, type[BaseSelect[Any]]] = {
    item.type.value: item for item in (Select, UserSelect, RoleSelect, MentionableSelect, LaneSelect)
}


def read_item(data: Payload) -> Item[Any]:
    """Create an item from the data of a message."""
    kind = read_int(data, "type")
    if kind in SELECTS:
        return _read_select(SELECTS[kind], data)
    reader = _READERS.get(kind)
    if reader is None:
        raise InvalidData(f"This version of veiled.py does not know the component type {kind}.")
    return reader(data)


def _read_children(data: Payload) -> list[Item[Any]]:
    return [read_item(child) for child in read_objects(data, "components")]


def _read_button(data: Payload) -> Item[Any]:
    return Button(
        style=ButtonStyle(read_int(data, "style")),
        label=optional_str(data, "label"),
        disabled=data.get("disabled") is True,
        custom_id=optional_str(data, "custom_id"),
        url=optional_str(data, "url"),
        emoji=emoji_from(data),
    )


def _read_select(cls: type[BaseSelect[Any]], data: Payload) -> Item[Any]:
    settings: dict[str, Any] = {
        "custom_id": read_str(data, "custom_id"),
        "placeholder": optional_str(data, "placeholder"),
        "min_values": read_int(data, "min_values", 1),
        "max_values": read_int(data, "max_values", 1),
        "disabled": data.get("disabled") is True,
    }
    if cls is Select:
        settings["options"] = [SelectOption.from_dict(item) for item in read_objects(data, "options")]
    elif cls is not MentionableSelect:
        settings["default_values"] = [Object(int(item["id"])) for item in data.get("default_values") or ()]
    if cls is LaneSelect:
        wanted = data.get("channel_types") or ()
        settings["lane_types"] = [kind for kind, number in LANE_TYPE_NUMBERS.items() if number in wanted]
    return cls(**settings)


def _read_section(data: Payload) -> Item[Any]:
    section: Section[Any] = Section(accessory=read_item(read_object(data, "accessory")))
    for child in _read_children(data):
        section.add_item(child)
    return section


def _read_url(data: Payload, key: str) -> str:
    return read_str(read_object(data, key), "url")


_READERS: dict[int, Callable[[Payload], Item[Any]]] = {
    1: lambda data: ActionRow(*_read_children(data)),
    2: _read_button,
    9: _read_section,
    10: lambda data: TextDisplay(read_str(data, "content")),
    11: lambda data: Thumbnail(
        _read_url(data, "media"),
        description=optional_str(data, "description"),
        spoiler=data.get("spoiler") is True,
    ),
    12: lambda data: MediaGallery(*map(MediaGalleryItem.from_dict, read_objects(data, "items"))),
    13: lambda data: File(_read_url(data, "file"), spoiler=data.get("spoiler") is True),
    14: lambda data: Separator(
        visible=data.get("divider") is not False, spacing=SeparatorSpacing(read_int(data, "spacing", 1))
    ),
    17: lambda data: Container(
        *_read_children(data),
        accent_color=optional_int(data, "accent_color"),
        spoiler=data.get("spoiler") is True,
    ),
}
