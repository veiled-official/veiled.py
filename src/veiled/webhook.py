from __future__ import annotations

import json
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from aiohttp import FormData

from .asset import read_asset
from .http import Route
from .mediatype import media_type
from .messageable import Messageable, PartialMessageable
from .object import Object
from .outgoing import MAX_FILES, message_body, one_or_many
from .payload import Payload, optional_id, optional_str, read_id, read_object, read_str
from .utils import MISSING

if TYPE_CHECKING:
    from .embed import Embed
    from .file import File
    from .lane import Lane
    from .message import Message
    from .room import Room
    from .state.connection import ConnectionState
    from .ui.view import MessageView

__all__ = ("Webhook",)


class Webhook(Object):
    """A webhook of a text lane or a voice lane.

    ``url`` is a secret: everyone who has it can send messages. Veiled sends it only for a new webhook and
    after :meth:`reset_url`. Otherwise it is ``None``.
    """

    def __init__(
        self, state: ConnectionState, data: Payload, *, room: Room | None, answer: object = None
    ) -> None:
        super().__init__(read_id(data, "id"))
        self._state = state
        self.name = read_str(data, "name")
        self.avatar = read_asset(state, data, "avatarUrl")
        self.lane_id = read_id(data, "laneId")
        self.creator_id = optional_id(data, "creatorId")
        self.room = room
        address = optional_str(answer, "webhookUrl") if isinstance(answer, dict) else None
        self.url = None if address is None else state.http.resolve_url(address)

    @property
    def lane(self) -> Lane | None:
        """The lane of the webhook, if it is in the cache."""
        return self.room.get_lane(self.lane_id) if self.room else None

    async def send(
        self,
        content: object = None,
        *,
        username: str | None = None,
        avatar_url: str | None = None,
        embed: Embed | None = None,
        embeds: Sequence[Embed] | None = None,
        file: File | None = None,
        files: Sequence[File] | None = None,
        view: MessageView | None = None,
    ) -> Message:
        """Send a message with the name and the avatar of the webhook, or with others.

        The bot needs the ``view_lanes``, ``send_messages`` and ``manage_webhooks`` permissions. Veiled has no
        way to limit the mentions in this message, so there is no ``allowed_mentions``.
        """
        all_embeds, all_files = one_or_many("embed", embed, embeds), one_or_many("file", file, files)
        if len(all_files) > MAX_FILES:
            raise ValueError(f"A message can have at most {MAX_FILES} files.")
        self._state.warn_about_mentions()
        body = await message_body(self._state.http, content, all_embeds, [], view)
        names = {"username": username, "avatar_url": avatar_url}
        body.update({key: value for key, value in names.items() if value is not None})
        answer = await self._execute(body, all_files)
        message = await self._state.create_message(self._place(), read_object(answer, "message"))
        self._state.views.watch(view, message.id)
        return message

    async def edit(
        self,
        *,
        name: str = MISSING,
        avatar_url: str | None = MISSING,
        lane: Object = MISSING,
    ) -> Webhook:
        """Edit the webhook and return the new version. ``lane`` moves it to another lane of the room."""
        body = webhook_body(name=name, avatar_url=avatar_url, lane=lane)
        if not body:
            raise TypeError("Pass name, avatar_url or lane.")
        data = read_object(await self._request("PATCH", "", json=body), "webhook")
        changed = Webhook(self._state, data, room=self.room)
        changed.url = self.url
        return changed

    async def reset_url(self) -> Webhook:
        """Replace the secret address. The old address stops working."""
        answer = await self._request("POST", "/token")
        return Webhook(self._state, read_object(answer, "webhook"), room=self.room, answer=answer)

    async def delete(self) -> None:
        """Delete the webhook."""
        await self._request("DELETE", "")

    async def _request(self, method: str, path: str, *, json: object = None) -> object:
        route = Route(method, "/webhooks/{webhook_id}" + path, webhook_id=self.id)
        return await self._state.http.request(route, json=json)

    async def _execute(self, body: Payload, files: Sequence[File]) -> object:
        route = Route("POST", "/bots/webhooks/{webhook_id}/messages", webhook_id=self.id)
        if not files:
            return await self._state.http.request(route, json=body)
        contents = [await file.read() for file in files]
        described = [
            {"id": index, "description": file.description}
            for index, file in enumerate(files)
            if file.description is not None
        ]
        if described:
            body["attachments"] = described

        def form() -> FormData:
            data = FormData()
            data.add_field("payload_json", json.dumps(body))
            for index, (file, content) in enumerate(zip(files, contents, strict=True)):
                data.add_field(
                    f"files[{index}]",
                    content,
                    filename=file.filename,
                    content_type=media_type(file.filename),
                )
            return data

        return await self._state.http.request(route, form=form)

    def _place(self) -> Messageable:
        lane = self.lane
        if isinstance(lane, Messageable):
            return lane
        return PartialMessageable(self._state, lane_id=self.lane_id, room=self.room)


def webhook_body(*, name: str = MISSING, avatar_url: str | None = MISSING, lane: Object = MISSING) -> Payload:
    options: dict[str, Any] = {"name": name, "avatarUrl": avatar_url}
    if lane is not MISSING:
        options["laneId"] = str(lane.id)
    return {key: value for key, value in options.items() if value is not MISSING}
