from __future__ import annotations

from typing import TYPE_CHECKING

from ..http import Route
from ..payload import Payload

if TYPE_CHECKING:
    from ..http import HTTPClient

COMMAND_PATH = "/interactions/commands/{interaction_id}"
COMPONENT_PATH = "/interactions/{interaction_id}"


class Endpoint:
    """The routes that answer one interaction. Commands and components have different routes."""

    def __init__(self, http: HTTPClient, interaction_id: str, *, command: bool) -> None:
        self._http = http
        self.id = interaction_id
        self.command = command

    def sibling(self, interaction_id: str) -> Endpoint:
        """Return the routes of a private message that followed this interaction."""
        return Endpoint(self._http, interaction_id, command=self.command)

    async def callback(self, body: Payload) -> Payload:
        return await self._request("POST", "/callback", body)

    async def follow_up(self, body: Payload) -> Payload:
        return await self._request("POST", "/followups", {"type": "reply", **body} if self.command else body)

    async def read_reply(self) -> Payload:
        return await self._request("GET", "/response")

    async def edit_reply(self, body: Payload) -> Payload:
        return await self._request("PATCH", "/response", body)

    async def delete_reply(self) -> None:
        await self._request("DELETE", "/response")

    async def _request(self, method: str, path: str, body: Payload | None = None) -> Payload:
        base = COMMAND_PATH if self.command else COMPONENT_PATH
        answer = await self._http.request(Route(method, base + path, interaction_id=self.id), json=body)
        return answer if isinstance(answer, dict) else {}
