from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from yarl import URL

import veiled

from .conftest import RecordingClient, eventually, running
from .support.fake_veiled import ROOM_ID, TOKEN, FakeVeiled, room_data, snowflake


async def test_malformed_token_sends_no_request(server: FakeVeiled) -> None:
    async with RecordingClient(server) as client:
        with pytest.raises(veiled.LoginFailure, match="malformed"):
            await client.start("not-a-token")
    assert server.requests == []


async def test_rejected_token(server: FakeVeiled) -> None:
    server.reply("GET /bots/@me", {"error": "Invalid bot token.", "code": "INVALID_BOT_TOKEN"}, status=401)
    async with RecordingClient(server) as client:
        with pytest.raises(veiled.LoginFailure, match="rejected") as caught:
            await client.start(TOKEN)
    assert TOKEN not in str(caught.value)
    assert server.handshakes == []


async def test_token_that_stops_working_ends_the_client(server: FakeVeiled) -> None:
    client = RecordingClient(server)
    async with client:
        bot = asyncio.create_task(client.start(TOKEN))
        await eventually(client.is_ready)
        server.refusals.append("Invalid bot token")
        server.reply("GET /bots/@me", {"error": "Invalid bot token."}, status=401)
        await server.drop()
        with pytest.raises(veiled.LoginFailure):
            await asyncio.wait_for(bot, 5)


async def test_gateway_token_check_that_fails_by_mistake_is_repeated(server: FakeVeiled) -> None:
    server.refusals.append("Invalid bot token")
    async with running(RecordingClient(server)):
        assert len(server.handshakes) == 2


async def test_unapproved_privileged_intent(server: FakeVeiled) -> None:
    server.refusals.append(
        "The bot requested a privileged gateway intent that has not been approved for this application."
    )
    async with RecordingClient(server, intents=veiled.Intents.all()) as client:
        with pytest.raises(veiled.PrivilegedIntentsRequired, match="message_content"):
            await client.start(TOKEN)


async def test_first_connection_is_repeated_when_the_shard_is_taken(server: FakeVeiled) -> None:
    server.refusals.append("This bot gateway shard is already connected or its lease is unavailable.")
    async with running(RecordingClient(server)):
        assert len(server.handshakes) == 2


async def test_reconnect_false_raises_the_first_failure(server: FakeVeiled) -> None:
    server.refusals.append("This bot gateway shard is already connected.")
    async with RecordingClient(server) as client:
        with pytest.raises(veiled.ConnectionClosed, match="already connected"):
            await client.start(TOKEN, reconnect=False)


async def test_failed_room_load_is_repeated(server: FakeVeiled) -> None:
    server.reply_once(f"GET /rooms/{ROOM_ID}/lanes", {"error": "Down"}, status=500)
    client = RecordingClient(server)
    async with running(client):
        assert client.names() == ["ready"]
        assert len(client.rooms) == 1


@pytest.mark.parametrize(("status", "text"), [(400, "Access denied"), (403, "Forbidden"), (404, "Not found")])
async def test_room_that_the_bot_left_during_the_load_is_skipped(
    server: FakeVeiled, status: int, text: str
) -> None:
    server.reply(f"GET /rooms/{ROOM_ID}/lanes", {"success": False, "error": text}, status=status)
    client = RecordingClient(server)
    async with running(client):
        assert client.rooms == []


async def test_shard_loads_only_its_rooms(server: FakeVeiled) -> None:
    other = snowflake(20, shard=1)
    server.reply("GET /bots/@me/rooms", {"rooms": [room_data(), room_data(other, "Second")]})
    server.seed_room(other, [], [])
    client = RecordingClient(server, shard_id=1, shard_count=2)
    async with running(client):
        assert [room.name for room in client.rooms] == ["Second"]
        assert client.rooms[0].shard_id == 1
        assert server.handshakes[0]["shard"] == [1, 2]
        await server.emit("BOT_ROOM_ADD", {"roomId": str(ROOM_ID)})
        await eventually(lambda: "BOT_ROOM_ADD" in client.names())
        assert len(client.rooms) == 1


async def test_setup_hook_runs_before_the_gateway_connects(server: FakeVeiled) -> None:
    class HookClient(RecordingClient):
        async def setup_hook(self) -> None:
            assert self.user is not None
            assert server.handshakes == []
            self.seen.append(("setup",))

    client = HookClient(server)
    async with running(client):
        await eventually(lambda: client.names() == ["setup", "ready"])


async def test_gateway_without_tls_is_refused(server: FakeVeiled, monkeypatch: pytest.MonkeyPatch) -> None:
    client = RecordingClient(server)
    async with client:
        await client.login(TOKEN)
        monkeypatch.setattr(client._http, "api_url", URL("https://api.example.test"))
        monkeypatch.setattr(client._http, "request", AsyncMock(return_value={"url": server.url}))
        with pytest.raises(veiled.GatewayNotFound, match="TLS"):
            await client.connect()


async def test_wrong_use_is_refused(server: FakeVeiled) -> None:
    with pytest.raises(ValueError, match="shard"):
        RecordingClient(server, shard_id=2, shard_count=2)
    with pytest.raises(TypeError, match="together"):
        RecordingClient(server, shard_id=0)
    with pytest.raises(ValueError, match="does not know"):
        RecordingClient(server, intents=veiled.Intents(1 << 20))
    with pytest.raises(TypeError, match="max_messages"):
        RecordingClient(server, max_messages=5)
    client = RecordingClient(server)
    with pytest.raises(veiled.ClientException, match="login"):
        await client.connect()
    await client.close()
    with pytest.raises(veiled.ClientException, match="closed"):
        await client.login(TOKEN)
