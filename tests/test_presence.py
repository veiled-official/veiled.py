from __future__ import annotations

import pytest

import veiled

from .conftest import RecordingClient, running
from .support.fake_veiled import FakeVeiled
from .support.rooms import bodies

ROUTE = "PATCH /bots/@me/presence"


async def test_change_presence(server: FakeVeiled) -> None:
    server.reply(ROUTE, {"success": True})
    client = RecordingClient(server)
    async with running(client):
        await client.change_presence(activity=veiled.Game("chess"), status=veiled.Status.idle)
        await client.change_presence(activity=veiled.Streaming(name="live", url="https://example.com/x"))
        await client.change_presence(status=veiled.Status.offline)
        with pytest.raises(TypeError, match="Activity"):
            await client.change_presence(activity="chess")  # type: ignore[arg-type]
    stream = {"name": "live", "type": "STREAMING", "url": "https://example.com/x"}
    assert bodies(server, ROUTE) == [
        {"status": "idle", "activities": [{"name": "chess", "type": "PLAYING"}]},
        {"status": "online", "activities": [stream]},
        {"status": "invisible", "activities": []},
    ]


def test_activities_are_equal_by_content() -> None:
    playing = veiled.Activity(name="chess", type=veiled.ActivityType.playing)
    assert playing == veiled.Game("chess")
    assert len({playing, veiled.Game("chess")}) == 1
