from __future__ import annotations

import asyncio
from typing import Any

import pytest

import veiled


@pytest.fixture
async def client() -> veiled.Client:
    return veiled.Client(intents=veiled.Intents.default())


async def test_wait_for_uses_the_check_and_unpacks_arguments(client: veiled.Client) -> None:
    waiting = asyncio.gather(
        client.wait_for("custom", check=lambda value: value == 2),
        client.wait_for("pair"),
        client.wait_for("nothing"),
    )
    await asyncio.sleep(0)
    client.dispatch("custom", 1)
    client.dispatch("custom", 2)
    client.dispatch("pair", 1, 2)
    client.dispatch("nothing")
    assert tuple(await waiting) == (2, (1, 2), None)


async def test_wait_for_registers_before_it_is_awaited(client: veiled.Client) -> None:
    waiting = client.wait_for("custom")
    client.dispatch("custom", 1)
    assert await waiting == 1


async def test_wait_for_timeout_and_failing_check(client: veiled.Client) -> None:
    with pytest.raises(TimeoutError):
        await client.wait_for("custom", timeout=0.01)
    waiting = client.wait_for("custom", check=lambda _: 1 / 0 > 0)
    client.dispatch("custom", 1)
    with pytest.raises(ZeroDivisionError):
        await waiting


async def test_custom_event_reaches_its_handler(client: veiled.Client) -> None:
    received: asyncio.Queue[int] = asyncio.Queue()

    @client.event
    async def on_custom(value: int) -> None:
        received.put_nowait(value)

    client.dispatch("custom", 7)
    assert await asyncio.wait_for(received.get(), 1) == 7


@pytest.mark.parametrize(
    ("name", "advice"),
    [("guild_join", "on_room_join"), ("poll_vote_add", "does not dispatch"), ("typing", "on_socket")],
)
async def test_event_that_never_arrives_is_refused(client: veiled.Client, name: str, advice: str) -> None:
    async def handler(*_: Any) -> None: ...

    handler.__name__ = f"on_{name}"
    with pytest.raises(veiled.UnsupportedFeature, match=advice):
        client.event(handler)
    with pytest.raises(veiled.UnsupportedFeature, match=advice):
        await client.wait_for(name)


async def test_subclass_with_an_unsupported_handler_cannot_log_in() -> None:
    class Bot(veiled.Client):
        async def on_poll_vote_add(self, vote: Any) -> None: ...

    bot = Bot(intents=veiled.Intents.default())
    with pytest.raises(veiled.UnsupportedFeature, match="on_poll_vote_add"):
        await bot.login("anything")


async def test_event_refuses_other_functions(client: veiled.Client) -> None:
    def on_ready() -> Any: ...

    async def ready() -> None: ...

    with pytest.raises(TypeError, match="coroutine"):
        client.event(on_ready)
    with pytest.raises(veiled.ClientException, match="on_"):
        client.event(ready)
    with pytest.raises(veiled.ClientException, match="prefix"):
        await client.wait_for("on_ready")
