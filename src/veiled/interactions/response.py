from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ..enums import InteractionResponseType, InteractionType
from ..errors import ClientException
from ..utils import MISSING
from .exchange import AnyMessage, Exchange

if TYPE_CHECKING:
    from ..app_commands.choice import Choice
    from ..attachment import Attachment
    from ..embed import Embed
    from ..file import File
    from ..ui.modal import Modal
    from ..ui.view import MessageView
    from .interaction import Interaction

__all__ = ("InteractionCallbackResponse", "InteractionResponse")


class InteractionCallbackResponse:
    """The result of an answer. ``resource`` is the message, if the answer has one."""

    def __init__(
        self,
        interaction: Interaction[Any],
        type: InteractionResponseType,
        resource: AnyMessage | None,
        *,
        ephemeral: bool,
    ) -> None:
        self.interaction = interaction
        self.type = type
        self.resource = resource
        self._ephemeral = ephemeral

    @property
    def id(self) -> str:
        """The ID of the interaction."""
        return self.interaction.id

    @property
    def message_id(self) -> int | str | None:
        """The ID of the message. A private message has a text as its ID."""
        return self.resource.id if self.resource is not None else None

    def is_thinking(self) -> bool:
        """Return whether the message still has to follow."""
        return self.type is InteractionResponseType.deferred_lane_message

    def is_ephemeral(self) -> bool:
        """Return whether only the user sees the answer."""
        return self._ephemeral


class InteractionResponse:
    """Sends the first answer to an interaction. Veiled waits 3 seconds for it.

    Files upload before the answer, and the upload counts against the 3 seconds. Call :meth:`defer` first if
    you send large files.
    """

    def __init__(self, interaction: Interaction[Any], exchange: Exchange) -> None:
        self._interaction = interaction
        self._exchange = exchange

    @property
    def type(self) -> InteractionResponseType | None:
        """The type of the answer, or ``None`` before the answer."""
        return self._exchange.type

    def is_done(self) -> bool:
        """Return whether the interaction has an answer."""
        return self._exchange.type is not None

    async def defer(self, *, ephemeral: bool = False, thinking: bool = False) -> InteractionCallbackResponse:
        """Tell Veiled that the answer follows within 15 minutes.

        After a component, ``thinking=False`` keeps the message as it is and ``thinking=True`` announces a new
        message. Veiled fixes the visibility here: ``ephemeral`` also applies to the first message that
        follows.
        """
        self._refuse_autocomplete()
        update = self._interaction.message is not None and not thinking
        response_type = (
            InteractionResponseType.deferred_message_update
            if update
            else InteractionResponseType.deferred_lane_message
        )
        await self._exchange.defer(response_type, ephemeral=ephemeral)
        return self._result()

    async def send_message(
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
    ) -> InteractionCallbackResponse:
        """Answer with a message of at most 2,000 characters. ``ephemeral`` shows it only to the user.

        Veiled has no way to limit the mentions in this message, so there is no ``allowed_mentions``.
        """
        self._refuse_autocomplete()
        await self._exchange.reply(
            ephemeral=ephemeral,
            content=content,
            embed=embed,
            embeds=embeds,
            file=file,
            files=files,
            view=view,
            delete_after=delete_after,
        )
        return self._result()

    async def edit_message(
        self,
        *,
        content: object = MISSING,
        embed: Embed | None = MISSING,
        embeds: Sequence[Embed] = MISSING,
        attachments: Sequence[Attachment | File] = MISSING,
        view: MessageView | None = MISSING,
        delete_after: float | None = None,
    ) -> InteractionCallbackResponse:
        """Edit the message of the component that the user used."""
        options = {
            "content": content,
            "embed": embed,
            "embeds": embeds,
            "attachments": attachments,
            "view": view,
        }
        await self._exchange.update(options)
        if delete_after is not None:
            await self._exchange.require_original().delete(delay=delete_after)
        return self._result()

    async def send_modal(self, modal: Modal, /) -> InteractionCallbackResponse:
        """Open a form. A form cannot open another form."""
        if self._interaction.type is InteractionType.modal_submit:
            raise ClientException("A submitted modal cannot open another modal.")
        self._refuse_autocomplete()
        await self._exchange.open_modal(modal)
        return self._result()

    async def autocomplete(self, choices: Sequence[Choice[Any]]) -> None:
        """Answer an autocomplete interaction with at most 25 choices."""
        if self._interaction.type is not InteractionType.autocomplete:
            raise ClientException("Only an autocomplete interaction takes choices.")
        await self._exchange.autocomplete([choice.to_dict() for choice in choices])

    def _refuse_autocomplete(self) -> None:
        if self._interaction.type is InteractionType.autocomplete:
            raise ClientException("An autocomplete interaction takes only choices.")

    def _result(self) -> InteractionCallbackResponse:
        exchange = self._exchange
        assert exchange.type is not None
        return InteractionCallbackResponse(
            self._interaction, exchange.type, exchange.original, ephemeral=exchange.ephemeral
        )
