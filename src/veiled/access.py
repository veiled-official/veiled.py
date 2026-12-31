from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from .errors import ClientException, HTTPException
from .http import Route
from .payload import optional_id, read_id, read_objects, read_permissions, read_str
from .permissions import Permissions

if TYPE_CHECKING:
    from .room import Room


class AccessSource(Protocol):
    """A command context or an interaction. It loads each answer once."""

    @property
    def _lane_id(self) -> int: ...

    async def _load(self, route: Route) -> Any: ...


@dataclass(frozen=True, slots=True)
class MemberAccess:
    """The roles of one member and the permissions that they give in the whole room."""

    permissions: Permissions
    role_ids: frozenset[int]
    role_names: frozenset[str]

    def has_role(self, role: int | str) -> bool:
        return role in (self.role_names if isinstance(role, str) else self.role_ids)


async def fetch_member_access(source: AccessSource, room: Room, user_id: int) -> MemberAccess:
    route = Route("GET", "/rooms/{room_id}/members/{user_id}/permissions", room_id=room.id, user_id=user_id)
    body = await source._load(route)
    roles = read_objects(body, "roles")
    value = read_permissions(body, "permissions").value if isinstance(body, dict) else 0
    role_ids = {read_id(role, "id") for role in roles}
    if room.default_role is not None:
        value |= room.default_role.permissions.value
        role_ids.add(room.default_role.id)
    if user_id == room.owner_id:
        value |= Permissions.administrator.bit
    names = frozenset(read_str(role, "name") for role in roles)
    return MemberAccess(Permissions(value), frozenset(role_ids), names)


async def fetch_lane_permissions(source: AccessSource, room: Room, user_id: int) -> Permissions:
    """Apply the overwrites of the lane in the same order as the server does."""
    access = await fetch_member_access(source, room, user_id)
    if access.permissions.administrator:
        return access.permissions
    default_id = room.default_role.id if room.default_role else None
    everyone, roles, member = (0, 0), (0, 0), (0, 0)
    for kind, target_id, allow, deny in await _fetch_overwrites(source):
        if kind == "member":
            member = (allow, deny) if target_id == user_id else member
        elif target_id == default_id:
            everyone = (allow, deny)
        elif target_id in access.role_ids:
            roles = (roles[0] | allow, roles[1] | deny)
    value = access.permissions.value
    for allow, deny in (everyone, roles, member):
        value = value & ~deny | allow
    return Permissions(value)


async def _fetch_overwrites(source: AccessSource) -> list[tuple[str, int | None, int, int]]:
    route = Route("GET", "/lanes/{lane_id}/permission-overwrites", lane_id=source._lane_id)
    try:
        body = await source._load(route)
    except HTTPException as error:
        raise ClientException(
            "Veiled did not return the permission overwrites of the lane. The bot needs the manage_lanes "
            "permission for has_permissions and bot_has_permissions. has_room_permissions and "
            f"bot_has_room_permissions work without it. Veiled answered: {error}"
        ) from error
    return [
        (
            read_str(row, "targetType"),
            optional_id(row, "targetId"),
            read_permissions(row, "allow").value,
            read_permissions(row, "deny").value,
        )
        for row in read_objects(body, "overwrites")
    ]


def missing_permissions(granted: Permissions, perms: dict[str, bool]) -> list[str]:
    if granted.administrator:
        granted = Permissions.all()
    return [name for name, wanted in perms.items() if getattr(granted, name) != wanted]
