from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, TypeAlias

from ..enums import InteractionResponseType
from ..errors import ClientException, IncompleteUpload, InteractionResponded, UnsupportedFeature
from ..message import Message, PartialMessage
from ..outgoing import edit_body, message_body, one_or_many, read_failures
from ..payload import Payload, read_id, read_object, read_str
from ..utils import MISSING
from .endpoint import Endpoint
from .ephemeral import EphemeralMessage

if TYPE_CHECKING:
    from ..ui.modal import Modal
    from .interaction import Interaction

_log = logging.getLogger(__name__)

AnyMessage: TypeAlias = Message | PartialMessage | EphemeralMessage
ResponseType = InteractionResponseType


class Exchange:
    """The answers to one interaction.

    Veiled accepts one callback for each interaction. A deferral uses that callback in part: the next answer
    completes it, and only then can the bot send more messages.
    """

    def __init__(self, interaction: Interaction[Any], endpoint: Endpoint) -> None:
        self._interaction = interaction
        self._state = interaction._state
        self._endpoint = endpoint
        self._answering = False
        self._waits_for_content = False
        self._completion = asyncio.Lock()
        self.type: ResponseType | None = None
        self.ephemeral = False
        self.original: AnyMessage | None = None

    async def defer(self, response_type: ResponseType, *, ephemeral: bool) -> None:
        with self._answer(response_type):
            await self._endpoint.callback({"type": "defer", "ephemeral": ephemeral})
            self.ephemeral = ephemeral
            self._waits_for_content = True
            if response_type is ResponseType.deferred_message_update:
                self.original = self._interaction.message

    async def reply(self, *, ephemeral: bool, **options: Any) -> AnyMessage:
        with self._answer(ResponseType.lane_message):
            self.ephemeral = ephemeral
            draft = await self._draft(**options)
            self.original, failures = await self._publish(draft, ephemeral)
        return await self._finish(self.original, failures, options)

    async def update(self, options: dict[str, Any]) -> None:
        with self._answer(ResponseType.message_update):
            self.original, failures = await self._update_source(options)
        if failures:
            raise IncompleteUpload(self.original, failures)

    async def open_modal(self, modal: Modal) -> None:
        with self._answer(ResponseType.modal):
            await self._endpoint.callback({"type": "modal", "modal": modal.to_dict()})
        self._state.views.add_modal(modal, self._interaction.user.id)

    async def autocomplete(self, choices: list[Payload]) -> None:
        with self._answer(ResponseType.autocomplete_result):
            await self._endpoint.callback({"type": "autocomplete", "choices": choices})

    async def follow_up(self, *, ephemeral: bool, **options: Any) -> AnyMessage:
        if self.type is None:
            raise ClientException("Answer the interaction with interaction.response before you follow up.")
        async with self._completion:
            if self._waits_for_content:
                if ephemeral and not self.ephemeral:
                    raise ClientException(
                        "The first message after defer() is visible to everyone. "
                        "Use defer(ephemeral=True) for a private message."
                    )
                draft = await self._draft(**options)
                message, failures = await self._publish(draft, self.ephemeral)
                self._waits_for_content = False
                if self.type is ResponseType.deferred_lane_message:
                    self.original = message
                return await self._finish(message, failures, options)
        if not ephemeral and self._interaction.lane._direct:
            raise UnsupportedFeature(
                "In a direct message, Veiled takes only private follow-ups. Pass ephemeral=True, or send a "
                "normal message with interaction.lane.send()."
            )
        draft = await self._draft(**options)
        answer = await self._endpoint.follow_up({**draft, "ephemeral": ephemeral})
        endpoint = self._endpoint.sibling(read_str(answer, "interactionId")) if ephemeral else self._endpoint
        message, failures = await self._read(answer, draft, endpoint, ephemeral)
        return await self._finish(message, failures, options)

    async def edit_original(self, options: dict[str, Any]) -> AnyMessage:
        async with self._completion:
            if self._waits_for_content:
                if self.type is ResponseType.deferred_message_update:
                    self.original, failures = await self._update_source(options)
                else:
                    self.original, failures = await self._publish_edit(options)
                self._waits_for_content = False
                if failures:
                    raise IncompleteUpload(self.original, failures)
                return self.original
        self.original = await self.require_original().edit(**options)
        return self.original

    def require_original(self) -> AnyMessage:
        if self.original is None:
            raise ClientException("This interaction has no original response yet.")
        return self.original

    @contextmanager
    def _answer(self, response_type: ResponseType) -> Iterator[None]:
        if self.type is not None or self._answering:
            raise InteractionResponded(self._interaction)
        self._answering = True
        try:
            yield
            self.type = response_type
        finally:
            self._answering = False

    async def _draft(self, **options: Any) -> Payload:
        embeds = one_or_many("embed", options.get("embed"), options.get("embeds"))
        files = one_or_many("file", options.get("file"), options.get("files"))
        return await message_body(
            self._state.http, options.get("content"), embeds, files, options.get("view")
        )

    async def _publish(self, draft: Payload, ephemeral: bool) -> tuple[AnyMessage, list[str]]:
        if not ephemeral:
            self._state.warn_about_mentions()
        answer = await self._endpoint.callback({"type": "reply", **draft, "ephemeral": ephemeral})
        return await self._read(answer, draft, self._endpoint, ephemeral)

    async def _publish_edit(self, options: dict[str, Any]) -> tuple[AnyMessage, list[str]]:
        draft = await edit_body(self._state.http, **options)
        if draft.pop("attachmentIds", None):
            raise ClientException("The response has no attachments to keep yet.")
        message, failures = await self._publish(draft, self.ephemeral)
        if options["view"] is not MISSING:
            self._state.views.watch(options["view"], message.id)
        return message, failures

    async def _update_source(self, options: dict[str, Any]) -> tuple[AnyMessage, list[str]]:
        source = self._interaction.message
        if source is None:
            raise ClientException("This interaction does not come from a message, so it cannot edit one.")
        body = await edit_body(self._state.http, **options)
        failures = read_failures(await self._endpoint.callback({"type": "update", **body}))
        if options["view"] is not MISSING:
            self._state.views.watch(options["view"], source.id)
        if isinstance(source, EphemeralMessage):
            source._apply(body)
            return source, failures
        return self._state.create_partial_message(self._interaction.lane, source.id), failures

    async def _read(
        self, answer: Payload, draft: Payload, endpoint: Endpoint, ephemeral: bool
    ) -> tuple[AnyMessage, list[str]]:
        lane = self._interaction.lane
        failures = read_failures(answer)
        files = len(draft.get("stagedUploadIds", ()))
        if ephemeral:
            private = EphemeralMessage(self._state, lane, endpoint)
            private._apply(draft)
            return (await private.fetch() if files else private), failures
        if "message" not in answer:
            return self._state.create_partial_message(lane, read_id(answer, "messageId")), failures
        message = await self._state.create_message(lane, read_object(answer, "message"))
        missing = files - len(message.attachments)
        if missing > 0 and not failures:
            failures = ["Veiled did not name the reason."] * missing
        return message, failures

    async def _finish(self, message: AnyMessage, failures: list[str], options: dict[str, Any]) -> AnyMessage:
        self._state.views.watch(options.get("view"), message.id)
        delay = options.get("delete_after")
        if delay is not None:
            await message.delete(delay=delay)
        if failures:
            raise IncompleteUpload(message, failures)
        return message
