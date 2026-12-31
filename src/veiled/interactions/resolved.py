from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..attachment import Attachment
from ..enums import AppCommandOptionType, ComponentType
from ..errors import InvalidData
from ..message import Message
from ..messageable import Messageable, PartialMessageable
from ..object import Object
from ..payload import Payload, optional_id, read_id, read_int
from ..role import Role
from ..user import User

if TYPE_CHECKING:
    from ..lane import Lane
    from .interaction import Interaction

THREAD_TYPES = frozenset((10, 11, 12))

OPTION_OF_COMPONENT = {
    ComponentType.user_select.value: AppCommandOptionType.user,
    ComponentType.role_select.value: AppCommandOptionType.role,
    ComponentType.mentionable_select.value: AppCommandOptionType.mentionable,
    ComponentType.lane_select.value: AppCommandOptionType.lane,
}


class CommandAttachment(Attachment):
    """A file that a user gave to a command. Only the bot can download it."""

    def __init__(self, interaction: Interaction[Any], data: Payload) -> None:
        super().__init__(interaction._state, {**data, "mimeType": data.get("content_type")})

    async def read(self) -> bytes:
        """Download the file.

        Veiled refuses the download after ``defer()`` until the bot sent a message. Read the file first, or
        answer before you read it.
        """
        return await self._state.http.download(self.url, authorize=True)


class ResolvedData:
    """Turns the IDs in an interaction into objects."""

    def __init__(self, interaction: Interaction[Any]) -> None:
        self._interaction = interaction
        self._state = interaction._state
        found = interaction.data.get("resolved")
        self._data: Payload = found if isinstance(found, dict) else {}

    async def component_values(self, component_type: int, values: list[str]) -> list[Any]:
        option_type = OPTION_OF_COMPONENT.get(component_type)
        if option_type is None:
            return values
        return [await self.convert(option_type, value) for value in values]

    async def convert(self, option_type: AppCommandOptionType, value: Any) -> Any:
        """Return the object of an option. Texts, numbers and switches stay as they are."""
        if option_type is AppCommandOptionType.user:
            return await self.user(int(value))
        if option_type is AppCommandOptionType.role:
            return self.role(int(value))
        if option_type is AppCommandOptionType.mentionable:
            return await self._mentionable(int(value))
        if option_type is AppCommandOptionType.lane:
            return self.lane(int(value))
        if option_type is AppCommandOptionType.attachment:
            return CommandAttachment(self._interaction, self._require("attachments", value))
        return float(value) if option_type is AppCommandOptionType.number else value

    async def user(self, user_id: int) -> User | Object:
        data = self._entry("users", user_id)
        if data is not None and "bot" in data:
            return self._state.users.store(
                {**data, "displayName": data.get("global_name"), "isBot": data["bot"]}
            )
        users = await self._state.users.resolve([user_id])
        return users[0] if users else Object(user_id)

    def role(self, role_id: int) -> Role | Object:
        room = self._interaction.room
        cached = room.get_role(role_id) if room else None
        data = self._entry("roles", role_id)
        if cached is None and room is not None and data is not None:
            return Role(room, data)
        return cached or Object(role_id)

    def lane(self, lane_id: int) -> Lane | PartialMessageable:
        room = self._interaction.room
        cached = room.get_lane(lane_id) if room else None
        if cached is not None:
            return cached
        data = self._entry("channels", lane_id) or {}
        parent_id = optional_id(data, "parent_id")
        if read_int(data, "type") in THREAD_TYPES and parent_id is not None:
            return PartialMessageable(self._state, lane_id=parent_id, thread_id=lane_id, room=room)
        return PartialMessageable(self._state, lane_id=lane_id, room=room)

    async def message(self, message_id: int) -> Message:
        """Return the target of a context menu. Veiled does not send its files and embeds here."""
        cached = self._state.messages.get(message_id)
        if cached is not None:
            return cached
        data = self._require("messages", message_id)
        lane = self.lane(read_id(data, "channel_id"))
        target = lane if isinstance(lane, Messageable) else self._interaction.lane
        return await target.fetch_message(message_id)

    async def _mentionable(self, target_id: int) -> User | Role | Object:
        role = self.role(target_id)
        return role if isinstance(role, Role) else await self.user(target_id)

    def _entry(self, kind: str, key: object) -> Payload | None:
        entries = self._data.get(kind)
        entry = entries.get(str(key)) if isinstance(entries, dict) else None
        return entry if isinstance(entry, dict) else None

    def _require(self, kind: str, key: object) -> Payload:
        entry = self._entry(kind, key)
        if entry is None:
            raise InvalidData(f"Veiled did not send the data of {kind} {key}.")
        return entry


__all__ = ("CommandAttachment", "ResolvedData")
