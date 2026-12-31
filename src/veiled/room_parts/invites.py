from __future__ import annotations

from collections.abc import Sequence

from ..invite import Invite, invite_body
from ..object import Object
from ..payload import Payload, read_object, read_objects
from .base import RoomPart


class RoomInvites(RoomPart):
    """The invites of a room."""

    async def create_invite(
        self,
        *,
        max_age: int = 0,
        max_uses: int = 0,
        temporary: bool = False,
        roles: Sequence[Object] = (),
    ) -> Invite:
        """Create an invite. ``max_age`` is in seconds, and 0 means no limit.

        ``roles`` are the roles that a new member gets. ``temporary`` removes the member after the visit.
        """
        return await self._create_invite(invite_body(max_age, max_uses, temporary=temporary, roles=roles))

    async def invites(self) -> list[Invite]:
        """Load the invites of the room. The bot needs the ``create_invite`` permission."""
        return await self._fetch_invites({})

    async def _create_invite(self, body: Payload) -> Invite:
        answer = await self._request("POST", "/invites", json=body)
        return Invite(self._state, read_object(answer, "invite"), self._self)

    async def _fetch_invites(self, query: dict[str, int | str]) -> list[Invite]:
        rows = read_objects(await self._request("GET", "/invites", query=query), "invites")
        return [Invite(self._state, row, self._self) for row in rows]
