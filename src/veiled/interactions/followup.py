from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ..message import Message, PartialMessage
from .endpoint import Endpoint
from .ephemeral import EphemeralMessage
from .exchange import AnyMessage, Exchange

if TYPE_CHECKING:
    from ..embed import Embed
    from ..file import File
    from ..ui.view import MessageView
    from .interaction import Interaction

__all__ = ("Followup",)


class Followup:
    """Sends more messages after the first answer, for 15 minutes.

    The ``message_id`` of a private message is a text. That of a public message is a number.
    """

    def __init__(self, interaction: Interaction[Any], exchange: Exchange, endpoint: Endpoint) -> None:
        self._interaction = interaction
        self._exchange = exchange
        self._endpoint = endpoint

    async def send(
        self,
        content: object = None,
        *,
        embed: Embed | None = None,
        embeds: Sequence[Embed] | None = None,
        file: File | None = None,
        files: Sequence[File] | None = None,
        view: MessageView | None = None,
        ephemeral: bool = False,
        delete_after: float | None = None,
    ) -> AnyMessage:
        """Send a message.

        The first message after ``defer()`` has the visibility of the deferral. A private message cannot
        follow a public deferral, so that raises :exc:`ClientException`.
        """
        return await self._exchange.follow_up(
            ephemeral=ephemeral,
            content=content,
            embed=embed,
            embeds=embeds,
            file=file,
            files=files,
            view=view,
            delete_after=delete_after,
        )

    async def fetch_message(self, message_id: int | str, /) -> Message | EphemeralMessage:
        """Load a message of this interaction."""
        return await self._message(message_id).fetch()

    async def edit_message(self, message_id: int | str, /, **options: Any) -> Message | EphemeralMessage:
        """Edit a message of this interaction. The options are those of :meth:`Message.edit`."""
        return await self._message(message_id).edit(**options)

    async def delete_message(self, message_id: int | str, /) -> None:
        """Delete a message of this interaction."""
        await self._message(message_id).delete()

    def _message(self, message_id: int | str) -> PartialMessage | EphemeralMessage:
        state, lane = self._interaction._state, self._interaction.lane
        if isinstance(message_id, str):
            return EphemeralMessage(state, lane, self._endpoint.sibling(message_id))
        return state.create_partial_message(lane, message_id)
