from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..attachment import Attachment
from ..embed import Embed, read_embed
from ..errors import IncompleteUpload
from ..outgoing import edit_body, read_failures
from ..payload import Payload, optional_str, read_objects
from ..utils import MISSING
from .endpoint import Endpoint

if TYPE_CHECKING:
    from ..file import File
    from ..messageable import Messageable
    from ..room import Room
    from ..state.connection import ConnectionState
    from ..ui.view import MessageView

__all__ = ("EphemeralMessage",)


class EphemeralMessage:
    """A message that only one user sees.

    Veiled does not store it as a normal message. Its ``id`` is a text, and nobody can reply to it, react to
    it or pin it. The bot can edit it for 15 minutes.
    """

    def __init__(
        self, state: ConnectionState, lane: Messageable, endpoint: Endpoint, data: Payload | None = None
    ) -> None:
        self._state = state
        self._endpoint = endpoint
        self.id = endpoint.id
        self.lane = lane
        self.content = ""
        self.embeds: list[Embed] = []
        self.components: list[Payload] = []
        self.attachments: list[Attachment] = []
        self._read(data or {})

    @property
    def room(self) -> Room | None:
        """The room of the message."""
        return self.lane._room

    async def fetch(self) -> EphemeralMessage:
        """Load the message again and return it."""
        self._read(await self._endpoint.read_reply())
        return self

    async def edit(
        self,
        *,
        content: object = MISSING,
        embed: Embed | None = MISSING,
        embeds: Sequence[Embed] = MISSING,
        attachments: Sequence[Attachment | File] = MISSING,
        delete_after: float | None = None,
        view: MessageView | None = MISSING,
    ) -> EphemeralMessage:
        """Edit the message. The options are those of :meth:`Message.edit`."""
        body = await edit_body(
            self._state.http, content=content, embed=embed, embeds=embeds, attachments=attachments, view=view
        )
        failures = read_failures(await self._endpoint.edit_reply(body))
        self._apply(body)
        if view is not MISSING:
            self._state.views.watch(view, self.id)
        if attachments is not MISSING:
            await self.fetch()
        if delete_after is not None:
            await self.delete(delay=delete_after)
        if failures:
            raise IncompleteUpload(self, failures)
        return self

    async def delete(self, *, delay: float | None = None) -> None:
        """Delete the message, or schedule the deletion after ``delay`` seconds."""
        if delay is None:
            await self._endpoint.delete_reply()
        else:
            self._state.schedule(delay, self.delete)

    def _apply(self, body: Payload) -> None:
        if "content" in body:
            self.content = body["content"]
        if "embeds" in body:
            self.embeds = [Embed.from_dict(item) for item in body["embeds"]]
        if "components" in body:
            self.components = body["components"]

    def _read(self, data: Payload) -> None:
        self.content = optional_str(data, "content") or ""
        self.embeds = [read_embed(item) for item in _objects(data, "embeds")]
        self.components = _objects(data, "components")
        self.attachments = [Attachment(self._state, item) for item in _objects(data, "attachments")]

    def __eq__(self, other: object) -> bool:
        return isinstance(other, EphemeralMessage) and other.id == self.id

    def __hash__(self) -> int:
        return hash(self.id)

    def __repr__(self) -> str:
        return f"<EphemeralMessage id={self.id!r} lane={self.lane!r}>"


def _objects(data: Payload, key: str) -> list[Payload]:
    return read_objects(data, key) if data.get(key) is not None else []
