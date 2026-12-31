from __future__ import annotations

import asyncio
from typing import Any

import veiled
from veiled.ext import commands

from .fake_veiled import LANE_ID, FakeVeiled, message_data, snowflake

SEND = f"POST /lanes/{LANE_ID}/messages"
FIRST_MESSAGE = 1000


def message_intents() -> veiled.Intents:
    intents = veiled.Intents.default()
    intents.message_content = True
    return intents


class CommandBot(commands.Bot):
    """A bot that runs messages without a gateway and records its events."""

    def __init__(self, server: FakeVeiled, prefix: Any = "!", **options: Any) -> None:
        super().__init__(prefix, intents=message_intents(), api_url=server.url, **options)
        self.server = server
        self.errors: list[commands.CommandError] = []
        self.completed: list[str] = []
        self._next_message = FIRST_MESSAGE
        server.reply(SEND, {"message": message_data(snowflake(1))})

    @property
    def home(self) -> veiled.Room:
        return self.rooms[0]

    async def on_command_error(self, context: commands.Context[Any], exception: Any, /) -> None:
        self.errors.append(exception)

    async def on_command_completion(self, ctx: commands.Context[Any]) -> None:
        self.completed.append(str(ctx.command))

    async def message(self, content: str, **extra: Any) -> veiled.Message:
        self._next_message += 1
        lane = self.get_lane(LANE_ID)
        assert isinstance(lane, veiled.TextLane)
        return await self._state.create_message(
            lane, message_data(snowflake(self._next_message), content, **extra)
        )

    async def say(self, content: str, **extra: Any) -> None:
        await self.process_commands(await self.message(content, **extra))
        for _ in range(3):
            await asyncio.sleep(0)

    def sent(self) -> list[str]:
        return [seen.body.get("content") for seen in self.server.requests if seen.route == SEND]

    def error(self) -> Any:
        assert len(self.errors) == 1, self.errors
        return self.errors.pop()
