from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest

import veiled

from .support.command_bot import CommandBot
from .support.fake_veiled import TOKEN, FakeVeiled

FAST = 0.05


@pytest.fixture
async def server() -> AsyncIterator[FakeVeiled]:
    fake = await FakeVeiled().start()
    yield fake
    await fake.stop()


@pytest.fixture(autouse=True)
def fast_reconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veiled.gateway.backoff.MAX_DELAY", FAST)
    monkeypatch.setattr("veiled.gateway.replay.ACK_RETRY_DELAYS", (FAST, FAST))


class RecordingClient(veiled.Client):
    """A client that records the events it dispatches."""

    def __init__(self, server: FakeVeiled, **options: Any) -> None:
        super().__init__(
            intents=options.pop("intents", veiled.Intents.default()), api_url=server.url, **options
        )
        self.seen: list[tuple[Any, ...]] = []

    def names(self) -> list[Any]:
        return [entry[0] for entry in self.seen]

    async def on_ready(self) -> None:
        self.seen.append(("ready",))

    async def on_resumed(self) -> None:
        self.seen.append(("resumed",))

    async def on_socket_event(self, name: str, payload: dict[str, Any]) -> None:
        self.seen.append((name, payload))


@asynccontextmanager
async def running(client: veiled.Client) -> AsyncIterator[asyncio.Task[None]]:
    async with client:
        bot = asyncio.create_task(client.start(TOKEN))
        ready = asyncio.create_task(client.wait_until_ready())
        await asyncio.wait({bot, ready}, timeout=5, return_when=asyncio.FIRST_COMPLETED)
        if bot.done():
            ready.cancel()
            await bot
        assert client.is_ready()
        yield bot
    await asyncio.wait_for(bot, 5)


async def eventually(condition: Callable[[], object]) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.005)


class EventLog(RecordingClient):
    """A client that also records the arguments of named events."""

    def __init__(self, server: FakeVeiled, *names: str, **options: Any) -> None:
        super().__init__(server, **options)
        self.log: list[tuple[str, tuple[Any, ...]]] = []
        for name in names:
            setattr(self, f"on_{name}", self._recorder(name))

    def _recorder(self, name: str) -> Any:
        async def record(*args: Any) -> None:
            self.log.append((name, args))

        return record

    def logged(self) -> list[str]:
        return [name for name, _ in self.log]


@pytest.fixture
async def bot(server: FakeVeiled) -> AsyncIterator[CommandBot]:
    command_bot = CommandBot(server)
    async with running(command_bot):
        yield command_bot
