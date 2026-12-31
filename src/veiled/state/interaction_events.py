from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from ..enums import InteractionType
from ..interactions import EphemeralMessage, Interaction
from ..interactions.endpoint import Endpoint
from ..interactions.resolved import ResolvedData
from ..message import Message, PartialMessage
from ..messageable import Messageable, PartialMessageable
from ..payload import Payload, read_id, read_int, read_object, read_objects, read_str
from .cache import RoomCache
from .connection import ConnectionState
from .sync import Emission

if TYPE_CHECKING:
    from ..app_commands.tree import CommandTree
    from ..client import Client

_log = logging.getLogger(__name__)

EPHEMERAL = 1 << 6


class InteractionEvents:
    """Creates interactions and hands each one to the command tree or to a view."""

    def __init__(self, client: Client, state: ConnectionState, cache: RoomCache) -> None:
        self._client = client
        self._state = state
        self._cache = cache
        self._tasks: set[asyncio.Task[None]] = set()
        self._warned_about_direct_messages = False
        self.tree: CommandTree[Any] | None = None

    def receive(self, payload: Payload) -> list[Emission]:
        if payload.get("guild_id") is None:
            self._warn_about_direct_messages()
            return []
        interaction = self._create(payload)
        task = asyncio.create_task(self._handle(interaction), name=f"veiled: interaction {interaction.id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return [("interaction", (interaction,))]

    async def _handle(self, interaction: Interaction[Any]) -> None:
        try:
            if interaction.type is InteractionType.component:
                await self._use_component(interaction)
            elif interaction.type is InteractionType.modal_submit:
                await self._submit_modal(interaction)
            elif self.tree is not None:
                await self.tree._call(interaction)
        except Exception:
            _log.exception("Ignoring exception while handling %r", interaction)

    async def _use_component(self, interaction: Interaction[Any]) -> None:
        data = interaction.data
        kind = read_int(data, "component_type")
        chosen = [str(value) for value in data.get("values") or ()]
        values = await ResolvedData(interaction).component_values(kind, chosen)
        await self._state.views.dispatch_component(interaction, kind, read_str(data, "custom_id"), values)

    async def _submit_modal(self, interaction: Interaction[Any]) -> None:
        data = interaction.data
        inputs: dict[str, Any] = {}
        for row in read_objects(data, "components"):
            nested = "components" in row
            field = read_objects(row, "components")[0] if nested else read_object(row, "component")
            inputs[read_str(field, "custom_id")] = field.get("values", [field.get("value")])
        await self._state.views.dispatch_modal(interaction, read_str(data, "custom_id"), inputs)

    def _create(self, payload: Payload) -> Interaction[Any]:
        lane = self._find_lane(payload)
        source = payload.get("message")
        message = self._read_message(lane, source) if isinstance(source, dict) else None
        user = read_object(payload, "user")
        return Interaction(
            state=self._state,
            client=self._client,
            payload=payload,
            lane=lane if message is None else message.lane,
            user=self._state.users.store(
                {**user, "displayName": user.get("global_name"), "isBot": user.get("bot") is True}
            ),
            message=message,
        )

    def _find_lane(self, payload: Payload) -> Messageable:
        lane_id = read_id(payload, "channel_id")
        lane = self._cache.get_lane(lane_id)
        if isinstance(lane, Messageable):
            return lane
        room = self._cache.rooms.get(read_id(payload, "guild_id"))
        return PartialMessageable(self._state, lane_id=lane_id, room=room)

    def _read_message(self, lane: Messageable, data: Payload) -> Message | PartialMessage | EphemeralMessage:
        message_id = read_str(data, "id")
        if read_int(data, "flags") & EPHEMERAL or not message_id.isdigit():
            endpoint = Endpoint(self._state.http, message_id, command=message_id.isdigit())
            return EphemeralMessage(self._state, lane, endpoint, data)
        cached = self._state.messages.get(int(message_id))
        return cached or self._state.create_partial_message(lane, int(message_id))

    def _warn_about_direct_messages(self) -> None:
        if not self._warned_about_direct_messages:
            self._warned_about_direct_messages = True
            _log.warning(
                "A user used a command or a component in a direct message. This version of veiled.py handles "
                "interactions only in rooms. Use on_socket_event for the others."
            )
