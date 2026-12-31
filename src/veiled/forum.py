from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Any

from .emoji import PartialEmoji
from .errors import ClientException
from .http import Route
from .object import Object
from .payload import Payload, optional_id, optional_str, read_id, read_str
from .utils import MISSING

if TYPE_CHECKING:
    from .lane import ForumLane

__all__ = ("ForumLayoutType", "ForumOrderType", "ForumTag")


class ForumOrderType(Enum):
    """The order of the posts in a forum."""

    latest_activity = "LATEST_ACTIVITY"
    creation_date = "CREATION_DATE"


class ForumLayoutType(Enum):
    """The layout of the posts in a forum."""

    not_set = "NOT_SET"
    list_view = "LIST_VIEW"
    gallery_view = "GALLERY_VIEW"


class ForumTag(Object):
    """A tag for the posts of a forum. A new tag has the ID 0 until Veiled stores it."""

    def __init__(
        self, *, name: str, emoji: str | PartialEmoji | None = None, moderated: bool = False
    ) -> None:
        super().__init__(0)
        self.name = name
        self.emoji = PartialEmoji.from_str(emoji) if isinstance(emoji, str) else emoji
        self.moderated = moderated
        self._lane: ForumLane | None = None

    @classmethod
    def _read(cls, lane: ForumLane, data: Payload) -> ForumTag:
        name, emoji_id = optional_str(data, "emojiName"), optional_id(data, "emojiId")
        emoji = PartialEmoji(name=name or "", id=emoji_id) if name or emoji_id else None
        tag = cls(name=read_str(data, "name"), emoji=emoji, moderated=data.get("moderated") is True)
        tag.id = read_id(data, "id")
        tag._lane = lane
        return tag

    async def edit(
        self,
        *,
        name: str = MISSING,
        emoji: str | PartialEmoji | None = MISSING,
        moderated: bool = MISSING,
    ) -> ForumTag:
        """Edit the tag and return the new version."""
        options = {"name": name, "emoji": emoji, "moderated": moderated}
        body = {key: value for key, value in options.items() if value is not MISSING}
        if not body:
            raise TypeError("Pass name, emoji or moderated.")
        if body.get("emoji") is not None:
            body["emoji"] = str(body["emoji"])
        lane = self._stored_in()
        return ForumTag._read(lane, await self._request(lane, "PATCH", json=body))

    async def delete(self) -> None:
        """Delete the tag."""
        await self._request(self._stored_in(), "DELETE")

    async def _request(self, lane: ForumLane, method: str, *, json: object = None) -> Any:
        return await lane._state.http.request(Route(method, "/tags/{tag_id}", tag_id=self.id), json=json)

    def _stored_in(self) -> ForumLane:
        if self._lane is None:
            raise ClientException("Veiled does not have this tag yet. Create it with ForumLane.create_tag().")
        return self._lane

    def __str__(self) -> str:
        return self.name


def emoji_fields(emoji: str | PartialEmoji | None, prefix: str) -> Payload:
    """Split an emoji into the ID and the name that lanes and tags store."""
    if emoji is None:
        return {f"{prefix}Id": None, f"{prefix}Name": None}
    parsed = PartialEmoji.from_str(emoji) if isinstance(emoji, str) else emoji
    return {f"{prefix}Id": str(parsed.id) if parsed.id else None, f"{prefix}Name": parsed.name}


def new_tag(tag: ForumTag) -> Payload:
    fields = emoji_fields(tag.emoji, "emoji")
    return {
        "name": tag.name,
        "moderated": tag.moderated,
        **{key: value for key, value in fields.items() if value is not None},
    }
