from __future__ import annotations

from typing import Literal

from ..emoji import PartialEmoji
from ..messageable import Messageable
from ..payload import Payload, read_id, read_str
from ..raw_events import RawReactionActionEvent, RawReactionClearEmojiEvent, RawReactionClearEvent
from .connection import ConnectionState
from .message_events import LaneAction, room_id_of
from .sync import Emission


class ReactionEvents:
    """Turns reaction events into client events."""

    def __init__(self, state: ConnectionState) -> None:
        self._state = state
        self.actions: dict[str, LaneAction] = {
            "MESSAGE_REACTION_ADD": self._add,
            "MESSAGE_REACTION_REMOVE": self._remove,
            "MESSAGE_REACTION_REMOVE_ALL": self._clear,
            "MESSAGE_REACTION_REMOVE_EMOJI": self._clear_emoji,
        }

    async def _add(self, lane: Messageable, data: Payload) -> list[Emission]:
        return await self._change("add", lane, data)

    async def _remove(self, lane: Messageable, data: Payload) -> list[Emission]:
        return await self._change("remove", lane, data)

    async def _change(
        self, change: Literal["add", "remove"], lane: Messageable, data: Payload
    ) -> list[Emission]:
        message_id, user_id = read_id(data, "messageId"), read_id(data, "userId")
        emoji = PartialEmoji.from_str(read_str(data, "emoji"))
        raw = RawReactionActionEvent(
            message_id=message_id,
            lane_id=lane._lane_id,
            room_id=room_id_of(lane),
            user_id=user_id,
            emoji=emoji,
            event_type="REACTION_ADD" if change == "add" else "REACTION_REMOVE",
        )
        emissions: list[Emission] = [(f"raw_reaction_{change}", (raw,))]
        message = self._state.messages.get(message_id)
        if message is None:
            return emissions
        apply = message._add_reaction if change == "add" else message._remove_reaction
        reaction = apply(emoji, user_id)
        if reaction is not None:
            users = await self._state.resolve_users(lane._room, [user_id])
            emissions += [(f"reaction_{change}", (reaction, user)) for user in users]
        return emissions

    async def _clear(self, lane: Messageable, data: Payload) -> list[Emission]:
        message_id = read_id(data, "messageId")
        raw = RawReactionClearEvent(message_id, lane._lane_id, room_id_of(lane))
        emissions: list[Emission] = [("raw_reaction_clear", (raw,))]
        message = self._state.messages.get(message_id)
        if message is not None and message.reactions:
            removed, message.reactions = message.reactions, []
            emissions.append(("reaction_clear", (message, removed)))
        return emissions

    async def _clear_emoji(self, lane: Messageable, data: Payload) -> list[Emission]:
        message_id = read_id(data, "messageId")
        emoji = PartialEmoji.from_str(read_str(data, "emoji"))
        room_id = room_id_of(lane)
        raw = RawReactionClearEmojiEvent(message_id, lane._lane_id, room_id, emoji)
        emissions: list[Emission] = [("raw_reaction_clear_emoji", (raw,))]
        message = self._state.messages.get(message_id)
        reaction = message._find_reaction(emoji) if message else None
        if message is not None and reaction is not None:
            message._drop_reaction(reaction)
            emissions.append(("reaction_clear_emoji", (reaction,)))
        return emissions
