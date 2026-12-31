from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from ..enums import InteractionType
from ..interactions import EphemeralMessage, Interaction
from ..interactions.endpoint import Endpoint
from ..interactions.resolved import ResolvedData
from ..member import Member
from ..message import Message, PartialMessage
from ..messageable import Messageable, PartialMessageable
from ..payload import Payload, read_id, read_int, read_object, read_objects, read_str
from .cache import RoomCache
from .connection import ConnectionState
from .sync import Emission

if TYPE_CHECKING:
    from ..app_commands.tree import CommandTree
    from ..client import Client
    from ..room import Room
    from ..user import User

_log = logging.getLogger(__name__)

EPHEMERAL = 1 << 6
DIRECT_PREFIX = "dm-private-"


class InteractionEvents:
    """Creates interactions and hands each one to the command tree or to a view."""

    def __init__(self, client: Client, state: ConnectionState, cache: RoomCache) -> None:
        self._client = client
        self._state = state
        self._cache = cache
        self._tasks: set[asyncio.Task[None]] = set()
        self.tree: CommandTree[Any] | None = None

    def receive(self, payload: Payload) -> list[Emission]:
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
        user = self._state.users.store_public(read_object(payload, "user"))
        lane = self._find_lane(payload, user)
        source = payload.get("message")
        message = self._read_message(lane, source) if isinstance(source, dict) else None
        return Interaction(
            state=self._state,
            client=self._client,
            payload=payload,
            lane=lane if message is None else message.lane,
            user=_read_member(lane._room, user, payload.get("member")),
            message=message,
        )

    def _find_lane(self, payload: Payload, user: User) -> Messageable:
        lane_id = read_id(payload, "channel_id")
        if payload.get("guild_id") is None:
            return self._state.direct_messages.get_or_create(lane_id, user)
        lane = self._cache.get_lane(lane_id)
        if isinstance(lane, Messageable):
            return lane
        room = self._cache.rooms.get(read_id(payload, "guild_id"))
        return PartialMessageable(self._state, lane_id=lane_id, room=room)

    def _read_message(self, lane: Messageable, data: Payload) -> Message | PartialMessage | EphemeralMessage:
        message_id = read_str(data, "id").removeprefix(DIRECT_PREFIX)
        if lane._direct and read_str(data, "id") != message_id:
            endpoint = Endpoint(self._state.http, message_id, kind="dm_component")
            return EphemeralMessage(self._state, lane, endpoint, data)
        if read_int(data, "flags") & EPHEMERAL or not message_id.isdigit():
            kind = "command" if message_id.isdigit() else "component"
            endpoint = Endpoint(self._state.http, message_id, kind=kind)
            return EphemeralMessage(self._state, lane, endpoint, data)
        cached = self._state.messages.get(int(message_id))
        return cached or self._state.create_partial_message(lane, int(message_id))


def _read_member(room: Room | None, user: User, data: object) -> User:
    if room is None or not isinstance(data, dict):
        return user
    roles = data.get("roles")
    role_ids = [int(role_id) for role_id in roles] if isinstance(roles, list) else []
    return room.get_member(user.id) or Member(room, user, nick=data.get("nick"), role_ids=role_ids)
