from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import veiled
from veiled import app_commands

from ..conftest import RecordingClient, eventually
from .fake_veiled import LANE_ID, MARA_ID, ROLE_ID, ROOM_ID, USER_ID, FakeVeiled, message_data, snowflake

COMMAND_ID = str(snowflake(70))
CLICK_ID = "6f1d3c52-6d0c-4d5e-9a63-0c6a4be0a111"
SOURCE_ID = snowflake(80)
REPLY_ID = snowflake(81)
COMMAND_CALLBACK = f"POST /interactions/commands/{COMMAND_ID}/callback"
COMMAND_FOLLOWUPS = f"POST /interactions/commands/{COMMAND_ID}/followups"
COMMAND_RESPONSE = f"/interactions/commands/{COMMAND_ID}/response"
CLICK_CALLBACK = f"POST /interactions/{CLICK_ID}/callback"
CLICK_FOLLOWUPS = f"POST /interactions/{CLICK_ID}/followups"

MARA_USER = {"id": str(MARA_ID), "username": "mara", "global_name": "Mara", "avatar": None}


def interaction_payload(kind: int, data: dict[str, Any], **extra: Any) -> dict[str, Any]:
    interaction_id = CLICK_ID if kind == 3 else COMMAND_ID
    return {
        "id": interaction_id,
        "interaction_id": interaction_id,
        "type": kind,
        "version": 1,
        "token": "secret",
        "issued_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "channel_id": str(LANE_ID),
        "guild_id": str(ROOM_ID),
        "data": data,
        "user": MARA_USER,
        "member": {"user": MARA_USER, "nick": None, "roles": [str(ROLE_ID)]},
        **extra,
    }


def option(name: str, kind: int, value: Any = None, **extra: Any) -> dict[str, Any]:
    return {"name": name, "type": kind, **({} if value is None else {"value": value}), **extra}


def source_message(**extra: Any) -> dict[str, Any]:
    return {
        "id": str(SOURCE_ID),
        "channel_id": str(LANE_ID),
        "guild_id": str(ROOM_ID),
        "author": {"id": str(USER_ID), "bot": True},
        **extra,
    }


class InteractionClient(RecordingClient):
    """A client with a command tree that records failures and starts interactions."""

    def __init__(self, server: FakeVeiled, **options: Any) -> None:
        super().__init__(server, **options)
        self.server = server
        self.tree = app_commands.CommandTree(self)
        self.failures: list[Exception] = []
        self.completed: list[Any] = []
        server.reply(COMMAND_CALLBACK, {"acknowledged": True, "message": message_data(REPLY_ID)})
        server.reply(CLICK_CALLBACK, {"acknowledged": True, "messageId": str(REPLY_ID)})

        @self.tree.error
        async def record(interaction: veiled.Interaction[Any], error: app_commands.AppCommandError) -> None:
            self.failures.append(error)

    async def on_app_command_completion(self, interaction: veiled.Interaction[Any], command: Any) -> None:
        self.completed.append(command)

    async def start_interaction(self, kind: int, data: dict[str, Any], **extra: Any) -> None:
        await self.server.emit("INTERACTION_CREATE", interaction_payload(kind, data, **extra))
        count = self.names().count("INTERACTION_CREATE")
        await eventually(lambda: self.names().count("INTERACTION_CREATE") > count)
        await eventually(lambda: not self._interactions._tasks)

    async def use(self, name: str, *options: dict[str, Any], **data: Any) -> None:
        await self.start_interaction(
            2, {"id": "1", "name": name, "type": 1, "options": list(options), **data}
        )

    async def click(self, custom_id: str, kind: int = 2, **data: Any) -> None:
        message = data.pop("message", source_message())
        await self.start_interaction(
            3, {"component_type": kind, "custom_id": custom_id, "values": [], **data}, message=message
        )

    def bodies(self, route: str) -> list[Any]:
        return [seen.body for seen in self.server.requests if seen.route == route]

    def error(self) -> Any:
        assert len(self.failures) == 1, self.failures
        return self.failures.pop()
