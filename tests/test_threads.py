from __future__ import annotations

import io
from collections.abc import AsyncIterator
from typing import Any

import pytest

import veiled

from .conftest import EventLog, eventually, running
from .support.fake_veiled import (
    LANE_ID,
    MARA,
    MARA_ID,
    ROOM_ID,
    USER_ID,
    FakeVeiled,
    lane_data,
    message_data,
    message_event,
    snowflake,
    thread_data,
)
from .support.rooms import bodies, text_lane

THREAD_ID = snowflake(60)
FORUM_ID = snowflake(61)
THREAD = f"/threads/{THREAD_ID}"
START = f"POST /lanes/{LANE_ID}/threads"
POST = f"POST /lanes/{FORUM_ID}/threads"
EVENTS = (
    "message",
    "raw_thread_delete",
    "raw_thread_update",
    "thread_create",
    "thread_delete",
    "thread_member_join",
    "thread_member_remove",
    "thread_update",
)


@pytest.fixture
async def client(server: FakeVeiled) -> AsyncIterator[EventLog]:
    lanes = [lane_data(LANE_ID, "general"), lane_data(FORUM_ID, "help", "FORUM")]
    server.reply(f"GET /rooms/{ROOM_ID}/lanes", {"lanes": lanes})
    server.reply(f"GET {THREAD}", {"thread": thread_data(THREAD_ID)})
    found = EventLog(server, *EVENTS)
    async with running(found):
        yield found


async def emit(client: EventLog, server: FakeVeiled, name: str, /, **data: Any) -> None:
    count = client.names().count(name)
    fields = {"threadId": str(THREAD_ID), "laneId": str(LANE_ID), "roomId": str(ROOM_ID), "isPrivate": False}
    await server.emit(name, {**fields, **data})
    await eventually(lambda: client.names().count(name) > count)


async def test_start_a_thread(client: EventLog, server: FakeVeiled) -> None:
    server.reply(START, {"thread": thread_data(THREAD_ID)}, status=201)
    lane = text_lane(client)
    message = lane.get_partial_message(snowflake(50))
    thread = await message.create_thread(name="Ideas", auto_archive_duration=60)
    assert bodies(server, START) == [
        {"name": "Ideas", "autoArchiveDuration": 3600, "starterMessageId": str(snowflake(50))}
    ]
    assert (thread.parent, thread.auto_archive_duration, thread.owner_id) == (lane, 1440, MARA_ID)
    assert lane.threads == [thread]
    await lane.create_thread(name="Ideas", message=message, private=True)
    assert bodies(server, START)[1]["isPrivate"] is True
    with pytest.raises(veiled.UnsupportedFeature, match="needs a message"):
        await lane.create_thread(name="Ideas")
    with pytest.raises(veiled.UnsupportedFeature, match="in a thread"):
        await thread.get_partial_message(1).create_thread(name="x")


async def test_messages_in_a_thread(client: EventLog, server: FakeVeiled) -> None:
    await server.emit("MESSAGE_CREATE", message_event(snowflake(51), threadId=str(THREAD_ID)))
    await server.emit("MESSAGE_CREATE", message_event(snowflake(52), threadId=str(THREAD_ID)))
    await eventually(lambda: client.logged().count("message") == 2)
    message = client.log[0][1][0]
    assert isinstance(message.lane, veiled.Thread)
    assert message.lane is client.log[1][1][0].lane
    assert server.routes().count(f"GET {THREAD}") == 1
    server.reply(f"POST /lanes/{LANE_ID}/messages", {"message": message_data(1, threadId=str(THREAD_ID))})
    reply = await message.lane.send("hi")
    assert reply.lane is message.lane
    assert server.requests[-1].body == {"content": "hi", "threadId": str(THREAD_ID)}


async def test_history_of_a_thread(client: EventLog, server: FakeVeiled) -> None:
    route = f"GET {THREAD}/messages"
    ids = [snowflake(100 + number) for number in range(130)]
    rows = [message_data(item, threadId=str(THREAD_ID)) for item in ids]
    thread = await client.rooms[0].fetch_thread(THREAD_ID)

    def pages() -> None:
        server.reply(route, {"messages": rows[100:]})
        server.reply_once(route, {"messages": rows[:100]})

    async def read(**options: Any) -> list[int]:
        pages()
        return [message.id async for message in thread.history(**options)]

    assert await read(limit=3) == ids[:-4:-1]
    assert server.requests[-1].query == {"limit": "100", "cursor": str(ids[99])}
    assert await read(limit=None) == ids[::-1]
    assert await read(limit=2, oldest_first=True) == ids[:2]
    assert await read(limit=None, before=veiled.Object(ids[2])) == [ids[1], ids[0]]
    assert await read(limit=0) == []
    with pytest.raises(veiled.UnsupportedFeature, match="around"):
        await read(limit=1, around=veiled.Object(1))


async def test_edit_a_thread(client: EventLog, server: FakeVeiled) -> None:
    thread = await client.rooms[0].fetch_thread(THREAD_ID)
    server.reply(f"PATCH {THREAD}", {"thread": thread_data(THREAD_ID, "Plans")})
    for action in ("archive", "unarchive", "lock", "unlock", "pin"):
        server.reply(f"POST {THREAD}/{action}", {"thread": thread_data(THREAD_ID, "Plans", isLocked=True)})
    server.requests.clear()
    changed = await thread.edit(name="Plans", archived=True, locked=True, pinned=False)
    assert (changed, changed.name, changed.locked) == (thread, "Plans", True)
    assert (thread.name, thread.locked) != ("Plans", True)
    assert server.routes() == [
        f"PATCH {THREAD}",
        f"POST {THREAD}/lock",
        f"GET {THREAD}",
        f"POST {THREAD}/archive",
    ]
    server.requests.clear()
    await thread.edit(archived=False, slowmode_delay=5, pinned=True)
    assert server.routes() == [
        f"POST {THREAD}/unarchive",
        f"PATCH {THREAD}",
        f"GET {THREAD}",
        f"POST {THREAD}/pin",
    ]
    with pytest.raises(TypeError):
        await thread.edit()
    server.reply(f"DELETE {THREAD}", None, status=204)
    await thread.delete()


async def test_thread_members(client: EventLog, server: FakeVeiled) -> None:
    thread = await client.rooms[0].fetch_thread(THREAD_ID)
    server.reply(f"POST {THREAD}/members", {"member": {}}, status=201)
    server.reply(f"DELETE {THREAD}/members/{USER_ID}", None)
    server.reply(f"GET {THREAD}/members", {"members": [{**MARA, "joinedAt": "2026-12-23T00:00:00Z"}]})
    await thread.join()
    assert server.requests[-1].body == {"userId": str(USER_ID)}
    await thread.leave()
    [member] = await thread.fetch_members()
    assert (member.id, member.user.name) == (MARA_ID, "mara")
    assert member.joined_at is not None


async def test_lists_of_threads(client: EventLog, server: FakeVeiled) -> None:
    route = f"GET /lanes/{LANE_ID}/threads"
    server.reply(route, {"threads": [thread_data(3, isArchived=True)]})
    server.reply_once(route, {"threads": [thread_data(1000 + n, isArchived=True) for n in range(100)]})
    found = [thread async for thread in text_lane(client).archived_threads(limit=None)]
    assert len(found) == 101
    assert server.requests[-1].query == {"archived": "true", "limit": "100", "cursor": "1099"}
    assert client.rooms[0].threads == []


async def test_posts_of_a_forum(client: EventLog, server: FakeVeiled) -> None:
    forum = client.rooms[0].forums[0]
    thread = thread_data(THREAD_ID, laneId=str(FORUM_ID))
    starter = message_data(5, "text", laneId=str(FORUM_ID))
    server.reply(POST, {"thread": thread, "starterMessage": starter}, status=201)
    server.reply("POST /uploads/staged", {"id": "a"})
    post = await forum.create_thread(
        name="Bug",
        content="text",
        file=veiled.File(io.BytesIO(b"x"), "a.txt"),
        applied_tags=[veiled.Object(9)],
    )
    message = {"content": "text", "stagedUploadIds": ["a"]}
    assert bodies(server, POST) == [{"name": "Bug", "message": message, "tagIds": ["9"]}]
    assert (post.thread.parent, post.message.lane) == (forum, post.thread)
    server.reply(POST, {"thread": thread, "starterMessage": starter, "uploadFailures": ["too big"]})
    with pytest.raises(veiled.IncompleteUpload):
        await forum.create_thread(name="Bug", content="text")


async def test_tags_of_a_forum(client: EventLog, server: FakeVeiled) -> None:
    forum = client.rooms[0].forums[0]
    data = {"id": "9", "laneId": str(FORUM_ID), "name": "Bug", "emojiName": "🐛", "emojiId": None}
    server.reply(f"GET /lanes/{FORUM_ID}/tags", [data])
    server.reply(f"POST /lanes/{FORUM_ID}/tags", data, status=201)
    server.reply("PATCH /tags/9", {**data, "name": "Bugs"})
    server.reply("DELETE /tags/9", None)
    [tag] = await forum.fetch_tags()
    assert (tag.id, tag.name, str(tag.emoji)) == (9, "Bug", "🐛")
    new = veiled.ForumTag(name="Bug", emoji="🐛")
    with pytest.raises(veiled.ClientException, match="create_tag"):
        await new.delete()
    assert (await forum.create_tag(new)).id == 9
    assert server.requests[-1].body == {"name": "Bug", "moderated": False, "emoji": "🐛"}
    assert (await tag.edit(name="Bugs", emoji=None)).name == "Bugs"
    assert server.requests[-1].body == {"name": "Bugs", "emoji": None}
    await tag.delete()


async def test_thread_events(client: EventLog, server: FakeVeiled) -> None:
    fields = {"name": "Ideas", "ownerId": str(MARA_ID), "isArchived": False, "isLocked": False}
    await emit(client, server, "THREAD_CREATE", **fields)
    await emit(client, server, "THREAD_CREATE", **fields)
    await emit(client, server, "THREAD_UPDATE", **{**fields, "name": "Plans", "oldName": "Ideas"})
    await emit(client, server, "THREAD_MEMBER_ADD", userId=str(USER_ID), gateway_event_id="1")
    await emit(client, server, "THREAD_MEMBER_ADD", userId=str(USER_ID))
    await emit(client, server, "THREAD_MEMBER_REMOVE", userId=str(USER_ID), isPrivate=True)
    await emit(client, server, "THREAD_DELETE", **fields)
    assert client.logged() == [
        "thread_create",
        "raw_thread_update",
        "thread_update",
        "thread_member_join",
        "thread_member_remove",
        "raw_thread_delete",
        "thread_delete",
    ]
    before, after = client.log[2][1]
    assert (before.name, after.name) == ("Ideas", "Plans")
    assert client.log[3][1][0].thread is after
    assert client.rooms[0].get_thread(THREAD_ID) is None


async def test_an_unknown_thread_has_only_raw_events(client: EventLog, server: FakeVeiled) -> None:
    await emit(client, server, "THREAD_UPDATE", name="Plans", isArchived=True)
    client.rooms[0]._threads.clear()
    await emit(client, server, "THREAD_DELETE", name="Plans")
    assert client.logged() == ["raw_thread_update", "raw_thread_delete"]
    assert client.log[0][1][0].thread.archived
    assert client.log[1][1][0].thread is None
