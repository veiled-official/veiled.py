from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest

import veiled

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
