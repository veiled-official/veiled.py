from __future__ import annotations

from typing import TYPE_CHECKING

from .asset import Downloadable
from .file import File
from .object import Object
from .payload import Payload, optional_int, optional_str, read_id, read_int, read_str

if TYPE_CHECKING:
    from .state.connection import ConnectionState

__all__ = ("Attachment",)


class Attachment(Downloadable, Object):
    """A file in a message. ``url`` stops working after about an hour."""

    def __init__(self, state: ConnectionState, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self._state = state
        self.filename = read_str(data, "filename")
        self.url = state.http.resolve_url(read_str(data, "url"))
        self.size = read_int(data, "size")
        self.content_type = optional_str(data, "mimeType")
        self.description = optional_str(data, "description")
        self.width = optional_int(data, "width")
        self.height = optional_int(data, "height")
        self._voice = data.get("isVoiceMessage") is True

    def is_spoiler(self) -> bool:
        """Return whether the file is hidden until a user opens it."""
        return self.filename.startswith("SPOILER_")

    def is_voice_message(self) -> bool:
        """Return whether the file is a voice message."""
        return self._voice

    async def to_file(self, *, filename: str | None = None, spoiler: bool = False) -> File:
        """Download the file and return it as a :class:`File` that can be sent."""
        content = await self.read()
        return File(content, filename or self.filename, spoiler=spoiler, description=self.description)

    def __str__(self) -> str:
        return self.url
