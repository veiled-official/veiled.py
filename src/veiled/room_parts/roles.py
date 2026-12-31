from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..payload import read_object
from ..role import Role
from ..role_options import role_body
from .base import RoomPart


class RoomRoles(RoomPart):
    """Changes to the roles of a room."""

    async def create_role(self, *, name: str = "new role", reason: str | None = None, **options: Any) -> Role:
        """Create a role.

        The options are ``permissions``, ``color``, ``hoist``, ``mentionable`` and ``display_icon``, which is
        a Unicode emoji.
        """
        body = role_body(name=name, **options)
        answer = await self._request("POST", "/roles", json=body, reason=reason)
        return Role(self._self, read_object(answer, "role"))

    async def edit_role_positions(self, positions: Mapping[Role, int]) -> None:
        """Move several roles with one request. A higher number is a higher role."""
        rows = [{"roleId": str(role.id), "position": position} for role, position in positions.items()]
        await self._request("PUT", "/roles/reorder", json={"positions": rows})
