from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import TYPE_CHECKING, Any, Self

from .errors import IncompleteUpload
from .forum import ForumTag
from .http import Route
from .invite import Invite, invite_body
from .lane_options import edit_lane_body
from .lane_type import LaneType
from .messageable import Messageable
from .object import Object
from .outgoing import message_body, one_or_many, read_failures
from .overwrites import PermissionOverwrite, read_overwrite, target_type
from .payload import (
    Payload,
    optional_id,
    optional_int,
    optional_str,
    read_id,
    read_int,
    read_object,
    read_objects,
    read_str,
)
from .thread import (
    Thread,
    ThreadWithMessage,
    read_thread,
    read_threads,
    refuse_empty_thread,
    start_thread,
    thread_body,
)
from .utils import MISSING
from .webhook import Webhook, webhook_body

if TYPE_CHECKING:
    from .file import File
    from .http import HTTPClient
    from .member import Member
    from .role import Role
    from .room import Room
    from .state.connection import ConnectionState
    from .user import User

__all__ = ("CategoryLane", "ForumLane", "Lane", "LaneType", "LinkLane", "StageLane", "TextLane", "VoiceLane")


class Lane(Object):
    """Base class of every lane in a room."""

    _state: ConnectionState

    def __init__(self, room: Room, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self.room = room
        self._state = room._state
        self._update(data)

    def _update(self, data: Payload) -> None:
        self.name = read_str(data, "name")
        self.type = LaneType(read_str(data, "type"))
        self.position = read_int(data, "position")
        self.category_id = optional_id(data, "parentId")
        self.nsfw = data.get("isNSFW") is True

    @property
    def category(self) -> CategoryLane | None:
        """The category that holds the lane."""
        parent = None if self.category_id is None else self.room.get_lane(self.category_id)
        return parent if isinstance(parent, CategoryLane) else None

    @property
    def mention(self) -> str:
        """The text that links to the lane."""
        return f"<#{self.id}>"

    def is_nsfw(self) -> bool:
        """Return whether the lane is age-restricted."""
        return self.nsfw

    async def edit(self, **options: Any) -> Self:
        """Edit the lane and return the new version.

        Every lane has ``name``, ``position``, ``overwrites`` and ``reason``. Every lane except a category has
        ``category``. The other options depend on the type:

        - Text lane: ``topic``, ``slowmode_delay``, ``nsfw``.
        - Voice lane: ``bitrate``, ``user_limit``, ``slowmode_delay``, ``nsfw``.
        - Stage lane: ``bitrate``, ``user_limit``, ``topic``, ``nsfw``.
        - Forum lane: ``topic``, ``slowmode_delay``, ``nsfw``, ``default_thread_slowmode_delay``,
          ``default_reaction_emoji``, ``default_sort_order``, ``default_layout``, ``require_tag``.
        - Link lane: ``url``.

        ``overwrites`` replaces all overwrites of the lane. ``category=None`` moves the lane out of its
        category. An option that the lane does not have raises :exc:`TypeError`.
        """
        body = edit_lane_body(self.type, options)
        data = read_object(await self._request("PATCH", "", json=body), "lane")
        return type(self)(self.room, data)

    async def delete(self) -> None:
        """Delete the lane."""
        await self._request("DELETE", "")

    async def clone(self, *, name: str | None = None) -> Self:
        """Create a copy of the lane without its messages."""
        body = {} if name is None else {"newName": name}
        data = read_object(await self._request("POST", "/clone", json=body), "lane")
        return type(self)(self.room, data)

    async def fetch_overwrites(self) -> dict[Role | Member | Object, PermissionOverwrite]:
        """Load the overwrites of the lane. The bot needs the ``manage_lanes`` permission.

        A role or a member that is not in the cache is an :class:`Object`.
        """
        rows = read_objects(await self._request("GET", "/permission-overwrites"), "overwrites")
        return dict(read_overwrite(self.room, row) for row in rows)

    async def set_permissions(
        self,
        target: Role | User,
        *,
        overwrite: PermissionOverwrite | None = MISSING,
        **permissions: bool | None,
    ) -> None:
        """Replace the overwrite of a role or a member. ``overwrite=None`` deletes it."""
        if overwrite is not MISSING and permissions:
            raise TypeError("Pass overwrite or single permissions, not both.")
        if overwrite is MISSING:
            if not permissions:
                raise TypeError("Pass overwrite or at least one permission.")
            overwrite = PermissionOverwrite(**permissions)
        path = "/permission-overwrites/{target_type}/{target_id}"
        parameters: dict[str, int | str] = {"target_type": target_type(target), "target_id": target.id}
        if overwrite is None:
            await self._request("DELETE", path, **parameters)
        else:
            await self._request("PUT", path, json=overwrite.to_dict(), **parameters)

    async def create_invite(
        self,
        *,
        max_age: int = 0,
        max_uses: int = 0,
        temporary: bool = False,
        roles: Sequence[Object] = (),
    ) -> Invite:
        """Create an invite that opens the lane. ``max_age`` is in seconds, and 0 means no limit."""
        body = invite_body(max_age, max_uses, temporary=temporary, roles=roles)
        return await self.room._create_invite({**body, "laneId": str(self.id)})

    async def invites(self) -> list[Invite]:
        """Load the invites of the lane."""
        return await self.room._fetch_invites({"laneId": self.id})

    async def _request(
        self, method: str, path: str, *, json: object = None, **parameters: int | str
    ) -> object:
        route = Route(method, "/lanes/{lane_id}" + path, lane_id=self.id, **parameters)
        return await self.room._state.http.request(route, json=json)

    def __str__(self) -> str:
        return self.name


class _TopicLane(Lane):
    def _update(self, data: Payload) -> None:
        super()._update(data)
        self.topic = optional_str(data, "topic")
        self.slowmode_delay = read_int(data, "slowmode")


class _ThreadedLane(_TopicLane):
    @property
    def threads(self) -> list[Thread]:
        """The active threads that the client knows. :meth:`active_threads` loads all of them."""
        return [thread for thread in self.room.threads if thread.parent_id == self.id]

    async def active_threads(self, *, limit: int | None = None) -> AsyncIterator[Thread]:
        """Load the threads that are not archived."""
        async for data in read_threads(self._http, self.id, archived=False, limit=limit):
            yield read_thread(self.room._state, data, room=self.room)

    async def archived_threads(self, *, limit: int | None = 100) -> AsyncIterator[Thread]:
        """Load the archived threads."""
        async for data in read_threads(self._http, self.id, archived=True, limit=limit):
            yield read_thread(self.room._state, data, room=self.room)

    @property
    def _http(self) -> HTTPClient:
        return self.room._state.http


class _WebhookLane(_TopicLane):
    async def create_webhook(self, *, name: str, avatar_url: str | None = None) -> Webhook:
        """Create a webhook. Veiled takes the public address of an avatar, not a file."""
        answer = await self._request("POST", "/webhooks", json=webhook_body(name=name, avatar_url=avatar_url))
        return Webhook(self.room._state, read_object(answer, "webhook"), room=self.room, answer=answer)

    async def webhooks(self) -> list[Webhook]:
        """Load the webhooks of the lane. Veiled does not send their secret addresses again."""
        rows = read_objects(await self._request("GET", "/webhooks"), "webhooks")
        return [Webhook(self.room._state, row, room=self.room) for row in rows]


class _MessageLane(Messageable, _WebhookLane):
    @property
    def _lane_id(self) -> int:
        return self.id

    @property
    def _room(self) -> Room:
        return self.room


class _AudioLane(_MessageLane):
    def _update(self, data: Payload) -> None:
        super()._update(data)
        kilobits = optional_int(data, "bitrateKbps")
        self.bitrate = None if kilobits is None else kilobits * 1000
        self.user_limit = read_int(data, "userLimit")


class TextLane(_MessageLane, _ThreadedLane):
    """A text lane."""

    async def create_thread(
        self,
        *,
        name: str,
        message: Object | None = None,
        auto_archive_duration: int | None = None,
        private: bool = False,
    ) -> Thread:
        """Start a thread at a message. Veiled has no thread without a message.

        ``auto_archive_duration`` is 60, 1440, 4320 or 10080 minutes.
        """
        return await start_thread(
            self,
            name=name,
            message=refuse_empty_thread(message),
            auto_archive_duration=auto_archive_duration,
            private=private,
        )


class VoiceLane(_AudioLane):
    """A voice lane. ``bitrate`` is in bits per second."""


class StageLane(_AudioLane):
    """A stage lane. ``bitrate`` is in bits per second."""


class ForumLane(_ThreadedLane):
    """A forum lane or a media lane."""

    def is_media(self) -> bool:
        """Return whether this is a media lane."""
        return self.type is LaneType.media

    async def fetch_tags(self) -> list[ForumTag]:
        """Load the tags for the posts."""
        rows = await self._request("GET", "/tags")
        return [ForumTag._read(self, row) for row in read_objects({"tags": rows}, "tags")]

    async def create_tag(self, tag: ForumTag, /) -> ForumTag:
        """Store a new tag and return it with its ID."""
        body: Payload = {"name": tag.name, "moderated": tag.moderated}
        if tag.emoji is not None:
            body["emoji"] = str(tag.emoji)
        data = await self._request("POST", "/tags", json=body)
        return ForumTag._read(self, read_object({"tag": data}, "tag"))

    async def create_thread(
        self,
        *,
        name: str,
        content: object = None,
        file: File | None = None,
        files: Sequence[File] | None = None,
        applied_tags: Sequence[Object] = (),
        auto_archive_duration: int | None = None,
    ) -> ThreadWithMessage:
        """Create a post with at most 5 tags. Veiled takes no embeds and no components in its first message.
        Veiled puts the name of the post before the text of that message.

        If Veiled publishes the post without some of its files, this method raises :exc:`IncompleteUpload`.
        """
        state = self.room._state
        body = thread_body(name, auto_archive_duration)
        body["message"] = await message_body(state.http, content, [], one_or_many("file", file, files), None)
        if applied_tags:
            body["tagIds"] = [str(tag.id) for tag in applied_tags]
        answer = await self._request("POST", "/threads", json=body)
        thread = read_thread(state, read_object(answer, "thread"), lane_id=self.id, room=self.room)
        message = await state.create_message(thread, read_object(answer, "starterMessage"))
        if failures := read_failures(answer):
            raise IncompleteUpload(message, failures)
        return ThreadWithMessage(thread, message)


class CategoryLane(Lane):
    """A category that groups lanes."""

    @property
    def lanes(self) -> list[Lane]:
        """The lanes in the category, in display order."""
        return [lane for lane in self.room.lanes if lane.category_id == self.id]

    async def create_text_lane(self, name: str, **options: Any) -> TextLane:
        """Create a text lane in the category."""
        return await self.room.create_text_lane(name, category=self, **options)

    async def create_voice_lane(self, name: str, **options: Any) -> VoiceLane:
        """Create a voice lane in the category."""
        return await self.room.create_voice_lane(name, category=self, **options)

    async def create_stage_lane(self, name: str, **options: Any) -> StageLane:
        """Create a stage lane in the category."""
        return await self.room.create_stage_lane(name, category=self, **options)

    async def create_forum(self, name: str, **options: Any) -> ForumLane:
        """Create a forum lane in the category."""
        return await self.room.create_forum(name, category=self, **options)


class LinkLane(Lane):
    """A lane that opens a URL."""

    def _update(self, data: Payload) -> None:
        super()._update(data)
        self.url = optional_str(data, "url")


_LANE_CLASSES: dict[LaneType, type[Lane]] = {
    LaneType.text: TextLane,
    LaneType.voice: VoiceLane,
    LaneType.stage: StageLane,
    LaneType.forum: ForumLane,
    LaneType.media: ForumLane,
    LaneType.category: CategoryLane,
    LaneType.link: LinkLane,
}


def create_lane(room: Room, data: Payload) -> Lane:
    return _LANE_CLASSES.get(LaneType(read_str(data, "type")), Lane)(room, data)
