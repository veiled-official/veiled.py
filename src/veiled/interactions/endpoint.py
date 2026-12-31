from __future__ import annotations

from typing import TYPE_CHECKING

from ..http import Route
from ..payload import Payload

if TYPE_CHECKING:
    from ..http import HTTPClient

COMMAND_PATH = "/interactions/commands/{interaction_id}"
COMPONENT_PATH = "/interactions/{interaction_id}"
DIRECT_PATH = "/dms/interactions/{interaction_id}"

PATHS = {"command": COMMAND_PATH, "component": COMPONENT_PATH, "dm_component": DIRECT_PATH}


class Endpoint:
    """The routes that answer one interaction. Each kind of interaction has its own routes."""

    def __init__(self, http: HTTPClient, interaction_id: str, *, kind: str) -> None:
        self._http = http
        self.id = interaction_id
        self.kind = kind

    def sibling(self, interaction_id: str) -> Endpoint:
        """Return the routes of a private message that followed this interaction."""
        return Endpoint(self._http, interaction_id, kind=self.kind)

    async def callback(self, body: Payload) -> Payload:
        return await self._request("POST", "/callback", body)

    async def follow_up(self, body: Payload) -> Payload:
        return await self._request(
            "POST", "/followups", {"type": "reply", **body} if self.kind == "command" else body
        )

    async def read_reply(self) -> Payload:
        return await self._request("GET", "/response")

    async def edit_reply(self, body: Payload) -> Payload:
        return await self._request("PATCH", "/response", body)

    async def delete_reply(self) -> None:
        await self._request("DELETE", "/response")

    async def _request(self, method: str, path: str, body: Payload | None = None) -> Payload:
        answer = await self._http.request(
            Route(method, PATHS[self.kind] + path, interaction_id=self.id), json=body
        )
        return answer if isinstance(answer, dict) else {}
