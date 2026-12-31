from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from ..enums import InteractionType
from ..http import Route
from ..message import Message
from ..messageable import Messageable
from ..payload import Payload, read_object, read_str
from ..utils import MISSING
from .endpoint import Endpoint
from .ephemeral import EphemeralMessage
from .exchange import AnyMessage, Exchange
from .followup import Followup
from .response import InteractionResponse

if TYPE_CHECKING:
    from ..app_commands.commands import Command
    from ..app_commands.context_menu import ContextMenu
    from ..app_commands.namespace import Namespace
    from ..attachment import Attachment
    from ..client import Client
    from ..embed import Embed
    from ..file import File
    from ..room import Room
    from ..state.connection import ConnectionState
    from ..ui.view import MessageView
    from ..user import User

__all__ = ("Interaction",)

ClientT = TypeVar("ClientT", bound="Client")

LIFETIME = timedelta(minutes=15)


class Interaction(Generic[ClientT]):
    """A use of an application command, a component or a modal.

    ``id`` is a text, because Veiled uses other IDs for components than for commands.
    """

    def __init__(
        self,
        *,
        state: ConnectionState,
        client: ClientT,
        payload: Payload,
        lane: Messageable,
        user: User,
        message: AnyMessage | None,
    ) -> None:
        self._state = state
        self._payload = payload
        self._loaded: dict[str, Any] = {}
        self.id = read_str(payload, "id")
        self.type = InteractionType(payload.get("type"))
        self.client = client
        self.lane = lane
        self.user = user
        self.message = message
        self._role_ids = _read_role_ids(payload)
        self.data = read_object(payload, "data")
        self.extras: dict[Any, Any] = {}
        self.command_failed = False
        self.command: Command | ContextMenu | None = None
        self.namespace: Namespace | None = None
        endpoint = Endpoint(state.http, self.id, kind=self._route_kind())
        self._exchange = Exchange(self, endpoint)
        self.response = InteractionResponse(self, self._exchange)
        self.followup = Followup(self, self._exchange, endpoint)
        self.created_at = _read_time(payload)

    @property
    def room(self) -> Room | None:
        """The room of the interaction. A direct message has none."""
        return self.lane._room

    @property
    def room_id(self) -> int | None:
        """The ID of the room."""
        return self.room.id if self.room else None

    @property
    def lane_id(self) -> int:
        """The ID of the lane. Veiled does not say whether a command was used in a thread."""
        return self.lane._lane_id

    @property
    def application_id(self) -> int | None:
        """The ID of the application."""
        return self.client.application_id

    @property
    def expires_at(self) -> datetime:
        """The time after which the bot can no longer answer."""
        return self.created_at + LIFETIME

    def is_expired(self) -> bool:
        """Return whether the bot can no longer answer."""
        return datetime.now(UTC) >= self.expires_at

    async def original_response(self) -> Message | EphemeralMessage:
        """Return the first answer, or the message of the component after an edit.

        Veiled does not return an edited public message, so this method loads it.
        """
        message = self._exchange.require_original()
        return message if isinstance(message, (Message, EphemeralMessage)) else await message.fetch()

    async def edit_original_response(
        self,
        *,
        content: object = MISSING,
        embed: Embed | None = MISSING,
        embeds: Sequence[Embed] = MISSING,
        attachments: Sequence[Attachment | File] = MISSING,
        view: MessageView | None = MISSING,
    ) -> AnyMessage:
        """Edit the first answer. After ``defer()`` this method sends it.

        After ``defer()`` on a component of a public message, the result is a :class:`PartialMessage`.
        """
        return await self._exchange.edit_original(
            {"content": content, "embed": embed, "embeds": embeds, "attachments": attachments, "view": view}
        )

    async def delete_original_response(self) -> None:
        """Delete the first answer. Veiled cannot delete a deferral that has no message yet."""
        await self._exchange.require_original().delete()

    @property
    def _lane_id(self) -> int:
        return self.lane_id

    async def _load(self, route: Route) -> Any:
        """Load an answer once for all checks of this interaction."""
        if route.path not in self._loaded:
            self._loaded[route.path] = await self._state.http.request(route)
        return self._loaded[route.path]

    def _route_kind(self) -> str:
        route = self._payload.get("callback_route")
        if route == "dm_component":
            return "dm_component"
        if self.type is InteractionType.component:
            return "command" if route == "command" else "component"
        return (
            "component" if self.type is InteractionType.modal_submit and route == "component" else "command"
        )

    def __repr__(self) -> str:
        return f"<Interaction id={self.id!r} type={self.type.name} user={self.user!r}>"


def _read_time(payload: Payload) -> datetime:
    return datetime.fromisoformat(read_str(payload, "issued_at"))


def _read_role_ids(payload: Payload) -> frozenset[int]:
    member = payload.get("member")
    roles = member.get("roles") if isinstance(member, dict) else None
    return frozenset(int(role_id) for role_id in roles or ())
