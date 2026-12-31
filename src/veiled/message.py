from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from .attachment import Attachment
from .embed import Embed, read_embed
from .emoji import PartialEmoji
from .errors import IncompleteUpload
from .http import Route
from .markup import restore_mentions
from .messageable import Messageable
from .object import Object
from .outgoing import edit_body, read_sent
from .payload import Payload, optional_id, optional_str, read_id, read_int, read_objects, read_str
from .reaction import Reaction
from .thread import Thread, start_thread
from .utils import MISSING

if TYPE_CHECKING:
    from .file import File
    from .lane import Lane
    from .role import Role
    from .room import Room
    from .state.connection import ConnectionState
    from .ui.view import MessageView
    from .user import User

__all__ = ("Message", "MessageReference", "PartialMessage")

_SYSTEM_FLAGS = 0b111111 << 16


class MessageReference:
    """Points to a message. ``resolved`` is the message if the cache held it, otherwise ``None``."""

    def __init__(
        self, *, message_id: int, lane_id: int, room_id: int | None = None, resolved: Message | None = None
    ) -> None:
        self.message_id = message_id
        self.lane_id = lane_id
        self.room_id = room_id
        self.resolved = resolved

    def __repr__(self) -> str:
        return f"<MessageReference message_id={self.message_id} lane_id={self.lane_id}>"


class PartialMessage(Object):
    """A message of which only the ID and the lane are known."""

    def __init__(self, *, state: ConnectionState, lane: Messageable, id: int) -> None:
        super().__init__(id)
        self._state = state
        self.lane = lane

    @property
    def room(self) -> Room | None:
        """The room of the message. It is ``None`` in a direct message or if the cache has no such room."""
        return self.lane._room

    async def fetch(self) -> Message:
        """Load the message."""
        return await self.lane.fetch_message(self.id)

    async def reply(self, content: object = None, **options: Any) -> Message:
        """Reply to the message. The options are those of :meth:`Messageable.send`."""
        return await self.lane.send(content, reference=self, **options)

    async def edit(
        self,
        *,
        content: object = MISSING,
        embed: Embed | None = MISSING,
        embeds: Sequence[Embed] = MISSING,
        attachments: Sequence[Attachment | File] = MISSING,
        delete_after: float | None = None,
        view: MessageView | None = MISSING,
    ) -> Message:
        """Edit the message and return the new version. An option that you leave out does not change.

        ``content=None`` removes the text and ``embed=None`` removes the embeds. ``attachments`` is the
        complete new list: attachments to keep and files to add. ``view=None`` removes the components.
        """
        body = await edit_body(
            self._state.http, content=content, embed=embed, embeds=embeds, attachments=attachments, view=view
        )
        data, failures = read_sent(await self._request("PATCH", "", json=body))
        message = await self._state.create_message(self.lane, data)
        if view is not MISSING:
            self._state.views.watch(view, message.id)
        if delete_after is not None:
            await message.delete(delay=delete_after)
        if failures:
            raise IncompleteUpload(message, failures)
        return message

    async def delete(self, *, delay: float | None = None) -> None:
        """Delete the message, or schedule the deletion after ``delay`` seconds.

        A scheduled deletion that fails goes to the log. It does not happen if the client closes first.
        """
        if delay is None:
            await self._request("DELETE", "")
        else:
            self._state.schedule(delay, self.delete)

    async def pin(self) -> None:
        """Pin the message."""
        await self._request("POST", "/pin")

    async def unpin(self) -> None:
        """Unpin the message."""
        await self._request("DELETE", "/pin")

    async def add_reaction(self, emoji: str | PartialEmoji | Reaction, /) -> None:
        """React with a Unicode emoji or a custom emoji."""
        await self._request("POST", "/reactions", json={"emoji": str(emoji)})

    async def remove_reaction(self, emoji: str | PartialEmoji | Reaction, member: Object) -> None:
        """Remove the reaction of one user."""
        if self._state.user is not None and member.id == self._state.user.id:
            await self._request("DELETE", "/reactions/{emoji}", emoji=str(emoji))
        else:
            self.lane._refuse_in_direct_message("the removal of the reactions of other users")
            await self._request(
                "DELETE", "/reactions/{emoji}/users/{user_id}", emoji=str(emoji), user_id=member.id
            )

    async def clear_reaction(self, emoji: str | PartialEmoji | Reaction) -> None:
        """Remove every reaction with one emoji."""
        self.lane._refuse_in_direct_message("clear_reaction")
        await self._request("DELETE", "/reactions/{emoji}/all", emoji=str(emoji))

    async def clear_reactions(self) -> None:
        """Remove every reaction."""
        self.lane._refuse_in_direct_message("clear_reactions")
        await self._request("DELETE", "/reactions")

    async def create_thread(
        self, *, name: str, auto_archive_duration: int | None = None, private: bool = False
    ) -> Thread:
        """Start a thread at the message. Veiled allows one thread for each message.

        ``auto_archive_duration`` is 60, 1440, 4320 or 10080 minutes.
        """
        return await start_thread(
            self.lane, name=name, message=self, auto_archive_duration=auto_archive_duration, private=private
        )

    def to_reference(self) -> MessageReference:
        """Return a reference to the message."""
        return MessageReference(
            message_id=self.id, lane_id=self.lane._lane_id, room_id=self.room.id if self.room else None
        )

    async def _request(
        self, method: str, template: str, *, json: object = None, **parameters: int | str
    ) -> object:
        base = "/dms/messages/{message_id}" if self.lane._direct else "/messages/{message_id}"
        route = Route(method, base + template, message_id=self.id, **parameters)
        return await self._state.http.request(route, json=json)


class Message(PartialMessage):
    """A message.

    Without the ``message_content`` intent, the gateway sends no ``content``, ``embeds``, ``attachments`` and
    ``components``. They are empty then. ``components`` holds the data of the API.
    :meth:`veiled.ui.View.from_message` turns it into objects.
    """

    def __init__(self, *, state: ConnectionState, lane: Messageable, data: Payload, author: User) -> None:
        super().__init__(state=state, lane=lane, id=read_id(data, "id"))
        self.author = author
        self.content = ""
        self.embeds: list[Embed] = []
        self.attachments: list[Attachment] = []
        self.components: list[Payload] = []
        self.reactions: list[Reaction] = []
        self.mentions: list[User] = []
        self.webhook_id = optional_id(data, "webhookId")
        self.reference = self._read_reference(data)
        self._targets: list[Payload] = []
        self._update(data)

    def _update(self, data: Payload) -> None:
        self.pinned = data.get("isPinned") is True
        self.edited_at = datetime.fromisoformat(read_str(data, "updatedAt")) if data.get("isEdited") else None
        self._system = bool(read_int(data, "flags") & _SYSTEM_FLAGS)
        if "content" in data:
            self.content = restore_mentions(optional_str(data, "content") or "")
        if "embeds" in data:
            self.embeds = [read_embed(item) for item in read_objects(data, "embeds")]
        if "attachments" in data:
            self.attachments = [Attachment(self._state, item) for item in read_objects(data, "attachments")]
        if "components" in data:
            self.components = read_objects(data, "components")
        if "reactions" in data:
            self._replace_reactions(read_objects(data, "reactions"))
        if "Mention" in data:
            self._targets = read_objects(data, "Mention")

    @property
    def raw_mentions(self) -> list[int]:
        """The IDs of the users that the message mentions."""
        return self._mentioned_ids("USER", r"<@!?(\d+)>")

    @property
    def raw_role_mentions(self) -> list[int]:
        """The IDs of the roles that the message mentions."""
        return self._mentioned_ids("ROLE", r"<@&(\d+)>")

    @property
    def raw_lane_mentions(self) -> list[int]:
        """The IDs of the lanes that the message links to."""
        return _find_ids(r"<#(\d+)>", self.content)

    @property
    def role_mentions(self) -> list[Role]:
        """The mentioned roles that are in the cache."""
        roles = [self.room.get_role(role_id) for role_id in self.raw_role_mentions] if self.room else []
        return [role for role in roles if role]

    @property
    def lane_mentions(self) -> list[Lane]:
        """The linked lanes that are in the cache."""
        lanes = [self.room.get_lane(lane_id) for lane_id in self.raw_lane_mentions] if self.room else []
        return [lane for lane in lanes if lane]

    @property
    def mention_everyone(self) -> bool:
        """Whether the message mentions ``@everyone`` or ``@here``."""
        return any(item.get("type") in ("EVERYONE", "HERE") for item in self._targets)

    def is_system(self) -> bool:
        """Return whether Veiled wrote the message, for example after a pin or for a new member."""
        return self._system

    def to_reference(self) -> MessageReference:
        """Return a reference to the message."""
        reference = super().to_reference()
        reference.resolved = self
        return reference

    def _read_reference(self, data: Payload) -> MessageReference | None:
        message_id = optional_id(data, "replyToId")
        if message_id is None:
            return None
        return MessageReference(
            message_id=message_id,
            lane_id=self.lane._lane_id,
            room_id=self.room.id if self.room else None,
            resolved=self._state.messages.get(message_id),
        )

    def _replace_reactions(self, rows: list[Payload]) -> None:
        self.reactions = []
        for row in rows:
            self._add_reaction(PartialEmoji.from_str(read_str(row, "emoji")), read_id(row, "userId"))

    def _find_reaction(self, emoji: PartialEmoji) -> Reaction | None:
        return next((item for item in self.reactions if _same_emoji(item, emoji)), None)

    def _add_reaction(self, emoji: PartialEmoji, user_id: int) -> Reaction | None:
        reaction = self._find_reaction(emoji)
        if reaction is None:
            reaction = Reaction(self, emoji, set())
            self.reactions = [*self.reactions, reaction]
        if user_id in reaction._user_ids:
            return None
        reaction._user_ids.add(user_id)
        return reaction

    def _remove_reaction(self, emoji: PartialEmoji, user_id: int) -> Reaction | None:
        reaction = self._find_reaction(emoji)
        if reaction is None or user_id not in reaction._user_ids:
            return None
        reaction._user_ids.remove(user_id)
        if not reaction.count:
            self._drop_reaction(reaction)
        return reaction

    def _drop_reaction(self, reaction: Reaction) -> None:
        self.reactions = [item for item in self.reactions if item is not reaction]

    def _mentioned_ids(self, kind: str, pattern: str) -> list[int]:
        targets = [optional_id(item, "targetId") for item in self._targets if item.get("type") == kind]
        found = [*_find_ids(pattern, self.content), *targets]
        return list(dict.fromkeys(item for item in found if item is not None))

    def _visible_state(self) -> tuple[object, ...]:
        attachments = [item.id for item in self.attachments]
        return (self.content, self.embeds, attachments, self.components, self.pinned, self.edited_at)

    def __repr__(self) -> str:
        return f"<Message id={self.id} lane={self.lane!r} author={self.author!r}>"


def _find_ids(pattern: str, text: str) -> list[int]:
    return list(dict.fromkeys(int(item) for item in re.findall(pattern, text)))


def _same_emoji(reaction: Reaction, emoji: PartialEmoji) -> bool:
    return PartialEmoji.from_str(str(reaction.emoji)) == emoji
