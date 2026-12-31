from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, TypeVar

from .asset import read_asset
from .lane import CategoryLane, ForumLane, Lane, StageLane, TextLane, VoiceLane
from .member import Member
from .payload import Payload, read_id, read_permissions, read_str
from .role import Role
from .room_parts import (
    RoomEvents,
    RoomGovernance,
    RoomInvites,
    RoomLanes,
    RoomMembers,
    RoomModeration,
    RoomRoles,
    RoomThreads,
)
from .thread import Thread

if TYPE_CHECKING:
    from .state.connection import ConnectionState

__all__ = ("Room",)

LaneT = TypeVar("LaneT", bound=Lane)


class Room(
    RoomMembers, RoomModeration, RoomLanes, RoomThreads, RoomRoles, RoomInvites, RoomEvents, RoomGovernance
):
    """A Veiled room that the bot is installed in."""

    def __init__(self, state: ConnectionState, data: Payload, *, shard_id: int) -> None:
        super().__init__(read_id(data, "id"))
        self._state = state
        self.shard_id = shard_id
        self._lanes: dict[int, Lane] = {}
        self._roles: dict[int, Role] = {}
        self._members: dict[int, Member] = {}
        self._threads: dict[int, Thread] = {}
        self._update(data)

    def _update(self, data: Payload) -> None:
        self.name = read_str(data, "name")
        self.owner_id = read_id(data, "ownerId")
        self.installed_permissions = read_permissions(data, "permissions")
        self.icon = read_asset(self._state, data, "icon")
        self.banner = read_asset(self._state, data, "banner")
        count = data.get("_count")
        self._member_count: int | None = count.get("RoomMember") if isinstance(count, dict) else None

    @property
    def member_count(self) -> int | None:
        """The number of members. Without the ``members`` intent, it is the number at the last update."""
        return len(self._members) or self._member_count

    @property
    def lanes(self) -> list[Lane]:
        """The lanes that Veiled lists for the bot, in display order."""
        return _in_order(self._lanes.values())

    @property
    def text_lanes(self) -> list[TextLane]:
        """The text lanes."""
        return self._lanes_of(TextLane)

    @property
    def voice_lanes(self) -> list[VoiceLane]:
        """The voice lanes."""
        return self._lanes_of(VoiceLane)

    @property
    def stage_lanes(self) -> list[StageLane]:
        """The stage lanes."""
        return self._lanes_of(StageLane)

    @property
    def forums(self) -> list[ForumLane]:
        """The forum lanes and media lanes."""
        return self._lanes_of(ForumLane)

    @property
    def categories(self) -> list[CategoryLane]:
        """The categories."""
        return self._lanes_of(CategoryLane)

    @property
    def roles(self) -> list[Role]:
        """The roles, lowest first."""
        return sorted(self._roles.values(), key=lambda role: (role.position, role.id))

    @property
    def default_role(self) -> Role | None:
        """The ``@everyone`` role."""
        return next((role for role in self._roles.values() if role.is_default()), None)

    def get_lane(self, lane_id: int, /) -> Lane | None:
        """Return a cached lane."""
        return self._lanes.get(lane_id)

    def get_role(self, role_id: int, /) -> Role | None:
        """Return a cached role."""
        return self._roles.get(role_id)

    def _lanes_of(self, lane_class: type[LaneT]) -> list[LaneT]:
        return [lane for lane in self.lanes if isinstance(lane, lane_class)]

    def __str__(self) -> str:
        return self.name


def _in_order(lanes: Iterable[Lane]) -> list[Lane]:
    return sorted(lanes, key=lambda lane: (lane.position, lane.id))
