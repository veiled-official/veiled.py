from __future__ import annotations

from dataclasses import dataclass

from ..lane import Lane, create_lane
from ..member import read_member
from ..payload import Payload, read_id
from ..role import Role
from ..room import Room
from .connection import ConnectionState
from .sync import Emission, sync_items, update_item


@dataclass(frozen=True, slots=True)
class RoomSnapshot:
    data: Payload
    lanes: list[Payload]
    roles: list[Payload]
    members: list[Payload]


class RoomCache:
    """The rooms of one shard. Each change returns the events that describe it."""

    def __init__(self, state: ConnectionState, shard_id: int) -> None:
        self.rooms: dict[int, Room] = {}
        self._state = state
        self._shard_id = shard_id

    def get_lane(self, lane_id: int) -> Lane | None:
        return next((lane for room in self.rooms.values() if (lane := room.get_lane(lane_id))), None)

    def replace(self, snapshots: list[RoomSnapshot]) -> list[Emission]:
        listed = {read_id(snapshot.data, "id") for snapshot in snapshots}
        emissions = [emission for room_id in self.rooms.keys() - listed for emission in self.remove(room_id)]
        for snapshot in snapshots:
            emissions += self.store(snapshot)
        return emissions

    def store(self, snapshot: RoomSnapshot) -> list[Emission]:
        room = self.rooms.get(read_id(snapshot.data, "id"))
        if room is not None:
            return [
                *self.update(room, snapshot.data),
                *self.sync_roles(room, snapshot.roles),
                *self.sync_lanes(room, snapshot.lanes),
                *self.sync_members(room, snapshot.members),
            ]
        room = Room(self._state, snapshot.data, shard_id=self._shard_id)
        self.sync_roles(room, snapshot.roles)
        self.sync_lanes(room, snapshot.lanes)
        self.sync_members(room, snapshot.members)
        self.rooms[room.id] = room
        return [("room_join", (room,))]

    def update(self, room: Room, data: Payload) -> list[Emission]:
        before, changed = update_item(room, data)
        return [("room_update", (before, room))] if changed else []

    def remove(self, room_id: int) -> list[Emission]:
        room = self.rooms.pop(room_id, None)
        return [("room_remove", (room,))] if room else []

    def sync_lanes(self, room: Room, received: list[Payload]) -> list[Emission]:
        return sync_items("lane", room._lanes, received, lambda data: create_lane(room, data))

    def sync_roles(self, room: Room, received: list[Payload]) -> list[Emission]:
        return sync_items("role", room._roles, received, lambda data: Role(room, data))

    def sync_members(self, room: Room, received: list[Payload]) -> list[Emission]:
        emissions: list[Emission] = []
        gone = dict(room._members)
        for member in (read_member(room, row) for row in received):
            current = gone.pop(member.id, None)
            if current is None:
                room._members[member.id] = member
                emissions.append(("member_join", (member,)))
                continue
            current._copy_user(member)
            before = current._change(
                nick=member.nick, _role_ids=member._role_ids, timed_out_until=member.timed_out_until
            )
            if before:
                emissions.append(("member_update", (before, current)))
        for member in gone.values():
            del room._members[member.id]
            emissions.append(("member_remove", (member,)))
        return emissions
