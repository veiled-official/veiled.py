from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

import veiled

from .conftest import RecordingClient, running
from .support.fake_veiled import LANE_ID, MARA, MARA_ID, FakeVeiled, message_data, snowflake

HISTORY = f"GET /lanes/{LANE_ID}/messages"
BULK = f"DELETE /lanes/{LANE_ID}/messages/bulk"
IDS = [snowflake(100 + number) for number in range(6)]


@pytest.fixture
async def lane(server: FakeVeiled) -> AsyncIterator[veiled.TextLane]:
    client = RecordingClient(server)
    async with running(client):
        found = client.get_lane(LANE_ID)
        assert isinstance(found, veiled.TextLane)
        yield found


def page(ids: list[int], **extra: Any) -> dict[str, Any]:
    return {"messages": [message_data(item) for item in ids], **extra}


def older_pages(server: FakeVeiled) -> None:
    server.reply(HISTORY, page(IDS[:2], hasMore=False, nextBefore=str(IDS[0])))
    server.reply_once(HISTORY, page(IDS[2:4], hasMore=True, nextBefore=str(IDS[2])))
    server.reply_once(HISTORY, page(IDS[4:], hasMore=True, nextBefore=str(IDS[4])))


def queries(server: FakeVeiled) -> list[dict[str, str]]:
    return [seen.query for seen in server.requests if seen.route == HISTORY]


async def test_history_reads_every_page_newest_first(server: FakeVeiled, lane: veiled.TextLane) -> None:
    older_pages(server)
    assert [message.id async for message in lane.history(limit=None)] == IDS[::-1]
    assert queries(server) == [
        {"limit": "100"},
        {"limit": "100", "before": str(IDS[4])},
        {"limit": "100", "before": str(IDS[2])},
    ]


async def test_history_stops_at_the_limit_and_at_after(server: FakeVeiled, lane: veiled.TextLane) -> None:
    older_pages(server)
    assert [message.id async for message in lane.history(limit=2)] == [IDS[5], IDS[4]]
    assert len(queries(server)) == 1
    older_pages(server)
    after = veiled.Object(IDS[2])
    found = [message.id async for message in lane.history(limit=None, after=after, oldest_first=False)]
    assert found == [IDS[5], IDS[4], IDS[3]]
    assert [message.id async for message in lane.history(limit=0)] == []


async def test_next_page_is_read_before_the_bot_can_delete_the_cursor(
    server: FakeVeiled, lane: veiled.TextLane
) -> None:
    older_pages(server)
    history = lane.history(limit=None)
    await anext(history)
    assert len(queries(server)) == 2
    await history.aclose()  # type: ignore[attr-defined]


async def test_history_after_a_message_is_oldest_first(server: FakeVeiled, lane: veiled.TextLane) -> None:
    server.reply(HISTORY, page(IDS[3:], hasMoreAfter=False, nextAfter=str(IDS[5])))
    server.reply_once(HISTORY, page(IDS[1:3], hasMoreAfter=True, nextAfter=str(IDS[2])))
    history = lane.history(after=veiled.Object(IDS[0]), before=veiled.Object(IDS[4]))
    assert [message.id async for message in history] == IDS[1:4]
    assert queries(server)[1] == {"limit": "98", "after": str(IDS[2])}


async def test_history_skips_thread_messages(server: FakeVeiled, lane: veiled.TextLane) -> None:
    in_thread = message_data(IDS[1], threadId="7")
    server.reply(
        HISTORY, {"messages": [message_data(IDS[0]), in_thread], "hasMore": False, "nextBefore": None}
    )
    assert [message.id async for message in lane.history()] == [IDS[0]]


async def test_history_refuses_what_veiled_cannot_do(lane: veiled.TextLane) -> None:
    with pytest.raises(veiled.UnsupportedFeature, match="oldest"):
        await anext(lane.history(oldest_first=True))
    with pytest.raises(veiled.UnsupportedFeature, match="date"):
        await anext(lane.history(before=lane.created_at))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="limit"):
        await anext(lane.history(around=veiled.Object(1), limit=None))


async def test_fetch_message(server: FakeVeiled, lane: veiled.TextLane) -> None:
    server.reply(HISTORY, page([IDS[0]]))
    assert (await lane.fetch_message(IDS[0])).id == IDS[0]
    assert queries(server) == [{"around": str(IDS[0]), "limit": "1"}]
    with pytest.raises(veiled.NotFound):
        await lane.fetch_message(IDS[1])
    server.reply(HISTORY, {"error": "Message not found in this lane"}, status=404)
    with pytest.raises(veiled.NotFound):
        await lane.fetch_message(IDS[0])


async def test_purge(server: FakeVeiled, lane: veiled.TextLane) -> None:
    older_pages(server)
    server.reply(BULK, {"deletedCount": 5})
    deleted = await lane.purge(limit=None, check=lambda message: message.id != IDS[3])
    assert [message.id for message in deleted] == [IDS[5], IDS[4], IDS[2], IDS[1], IDS[0]]
    assert server.requests[-1].body == {"messageIds": [str(message.id) for message in deleted]}


async def test_delete_messages_limit(server: FakeVeiled, lane: veiled.TextLane) -> None:
    await lane.delete_messages([])
    with pytest.raises(veiled.ClientException, match="100"):
        await lane.delete_messages([veiled.Object(number) for number in range(1, 102)])
    assert BULK not in server.routes()


async def test_pins_load_authors_that_lack_the_bot_flag(server: FakeVeiled, lane: veiled.TextLane) -> None:
    route = f"GET /lanes/{LANE_ID}/pins"
    author = {key: value for key, value in MARA.items() if key != "isBot"}
    first = message_data(IDS[1], author=author, isPinned=True, pinnedAt="2026-12-24T00:00:00.000Z")
    second = message_data(IDS[0], author=author, isPinned=True, pinnedAt="2026-12-23T00:00:00.000Z")
    server.reply(route, {"messages": [second], "hasMore": False})
    server.reply_once(route, {"messages": [first], "hasMore": True})
    server.reply(f"GET /users/{MARA_ID}", {**MARA, "isBot": True})
    pins = [message async for message in lane.pins()]
    assert [message.id for message in pins] == [IDS[1], IDS[0]]
    assert all(message.author.bot and message.pinned for message in pins)
    assert server.routes().count(f"GET /users/{MARA_ID}") == 1
    assert server.requests[-1].query == {"limit": "49", "before": "2026-12-24T00:00:00.000Z"}
