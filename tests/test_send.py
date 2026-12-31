from __future__ import annotations

import io
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

import veiled

from .conftest import RecordingClient, eventually, running
from .support.fake_veiled import LANE_ID, MARA_ID, USER_ID, FakeVeiled, message_data, snowflake

SEND = f"POST /lanes/{LANE_ID}/messages"
STAGE = "POST /uploads/staged"
MESSAGE_ID = snowflake(100)
EDIT = f"PATCH /messages/{MESSAGE_ID}"
DELETE = f"DELETE /messages/{MESSAGE_ID}"


@pytest.fixture
async def lane(server: FakeVeiled) -> AsyncIterator[veiled.TextLane]:
    server.reply(SEND, {"message": message_data(MESSAGE_ID)})
    server.reply(EDIT, {"message": message_data(MESSAGE_ID, "new", isEdited=True)})
    server.reply(DELETE, {"success": True})
    client = RecordingClient(server)
    async with running(client):
        found = client.get_lane(LANE_ID)
        assert isinstance(found, veiled.TextLane)
        yield found


def sent(server: FakeVeiled, route: str = SEND) -> Any:
    return [seen.body for seen in server.requests if seen.route == route][-1]


async def test_send_text(server: FakeVeiled, lane: veiled.TextLane) -> None:
    message = await lane.send("hi")
    assert sent(server) == {"content": "hi"}
    assert (message.id, message.content, message.author.name) == (MESSAGE_ID, "hi", "mara")
    assert message.lane is lane
    assert message.room is lane.room
    await lane.send(5)
    assert sent(server) == {"content": "5"}


async def test_send_embed(server: FakeVeiled, lane: veiled.TextLane) -> None:
    embed = veiled.Embed(title="T", color=veiled.Color.red()).add_field(name="a", value=1)
    await lane.send(embed=embed)
    assert sent(server) == {
        "embeds": [{"title": "T", "color": 0xE74C3C, "fields": [{"name": "a", "value": "1", "inline": True}]}]
    }
    with pytest.raises(TypeError, match="not both"):
        await lane.send(embed=embed, embeds=[embed])
    with pytest.raises(TypeError, match="Embed"):
        await lane.send(embed="text")  # type: ignore[arg-type]


async def test_reply_and_mention_author(server: FakeVeiled, lane: veiled.TextLane) -> None:
    message = await lane.send("hi")
    await message.reply("yes", mention_author=False)
    assert sent(server) == {
        "content": "yes",
        "replyToId": str(MESSAGE_ID),
        "allowed_mentions": {"parse": ["everyone", "users", "roles"], "replied_user": False},
    }
    await lane.send("yes", reference=message.to_reference())
    assert sent(server) == {"content": "yes", "replyToId": str(MESSAGE_ID)}


async def test_reply_in_a_thread_stays_in_the_thread(server: FakeVeiled, lane: veiled.TextLane) -> None:
    server.reply(SEND, {"message": message_data(MESSAGE_ID, threadId="77")})
    message = await lane.send("hi")
    assert isinstance(message.lane, veiled.PartialMessageable)
    assert (message.lane.id, message.lane.lane_id, message.room) == (77, LANE_ID, lane.room)
    server.reply("GET /threads/77/messages", {"messages": []})
    assert [item async for item in message.lane.history()] == []
    await message.reply("yes")
    assert sent(server) == {"content": "yes", "replyToId": str(MESSAGE_ID), "threadId": "77"}
    with pytest.raises(veiled.UnsupportedFeature, match="typing"):
        message.lane.typing()


async def test_send_files(server: FakeVeiled, lane: veiled.TextLane, tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_bytes(b"# Notes")
    server.replies[STAGE] = []
    server.reply(STAGE, {"id": "b"})
    server.reply_once(STAGE, {"id": "a"})
    files = [veiled.File(path, description="My notes"), veiled.File(io.BytesIO(b"x"), "a.png", spoiler=True)]
    await lane.send(files=files)
    uploads = [seen.body for seen in server.requests if seen.route == STAGE]
    assert uploads[0][0][0] == "description"
    assert uploads[0][0][3] == b"My notes"
    assert uploads[0][1] == ("file", "notes.md", "text/markdown", b"# Notes")
    assert uploads[1] == [("file", "SPOILER_a.png", "image/png", b"x")]
    assert sent(server) == {"stagedUploadIds": ["a", "b"]}


async def test_upload_is_complete_after_a_rate_limit(server: FakeVeiled, lane: veiled.TextLane) -> None:
    server.reply(STAGE, {"id": "a"})
    server.reply_once(STAGE, {"error": "Slow down"}, status=429, headers={"Retry-After": "0.01"})
    file = veiled.File(io.BytesIO(b"content"), "a.txt")
    await lane.send(file=file)
    await lane.send(file=file)
    assert [seen.body[0][3] for seen in server.requests if seen.route == STAGE] == [b"content"] * 3


async def test_message_without_all_its_files_raises(server: FakeVeiled, lane: veiled.TextLane) -> None:
    server.reply(STAGE, {"id": "a"})
    server.reply(SEND, {"message": message_data(MESSAGE_ID), "uploadFailures": ["a.exe is not allowed"]})
    with pytest.raises(veiled.IncompleteUpload, match="not allowed") as caught:
        await lane.send("hi", file=veiled.File(b"x", "a.exe"))
    assert caught.value.message.id == MESSAGE_ID
    assert server.routes().count(SEND) == 1


async def test_edit(server: FakeVeiled, lane: veiled.TextLane) -> None:
    partial = lane.get_partial_message(MESSAGE_ID)
    message = await partial.edit(content="new")
    assert sent(server, EDIT) == {"content": "new"}
    assert message.content == "new"
    assert message.edited_at is not None
    await partial.edit(content=None, embed=None)
    assert sent(server, EDIT) == {"content": "", "embeds": []}
    server.reply(STAGE, {"id": "s"})
    attachment = {"id": "9", "filename": "a.png", "url": "/api/v1/attachments/9/view?hm=1", "size": 3}
    server.reply(SEND, {"message": message_data(MESSAGE_ID, attachments=[attachment])})
    kept = (await lane.send("x")).attachments
    await partial.edit(attachments=[*kept, veiled.File(b"x", "b.txt")])
    assert sent(server, EDIT) == {"attachmentIds": ["9"], "stagedUploadIds": ["s"]}
    with pytest.raises(TypeError, match="Pass content"):
        await partial.edit()


async def test_delete_after(server: FakeVeiled, lane: veiled.TextLane) -> None:
    await lane.send("hi", delete_after=0.01)
    await eventually(lambda: DELETE in server.routes())


async def test_reactions_and_pins(server: FakeVeiled, lane: veiled.TextLane) -> None:
    base = f"/messages/{MESSAGE_ID}"
    partial = lane.get_partial_message(MESSAGE_ID)
    custom = veiled.PartialEmoji(name="wave", id=5)
    bot = veiled.Object(USER_ID)
    for method, path in [
        ("POST", "/reactions"),
        ("DELETE", "/reactions/👍"),
        ("DELETE", f"/reactions/<:wave:5>/users/{MARA_ID}"),
        ("DELETE", "/reactions/👍/all"),
        ("DELETE", "/reactions"),
        ("POST", "/pin"),
        ("DELETE", "/pin"),
    ]:
        server.reply(f"{method} {base}{path}", {})
    await partial.add_reaction("👍")
    assert sent(server, f"POST {base}/reactions") == {"emoji": "👍"}
    await partial.add_reaction(custom)
    assert sent(server, f"POST {base}/reactions") == {"emoji": "<:wave:5>"}
    await partial.remove_reaction("👍", bot)
    await partial.remove_reaction(custom, veiled.Object(MARA_ID))
    await partial.clear_reaction("👍")
    await partial.clear_reactions()
    await partial.pin()
    await partial.unpin()
    assert server.routes()[-6:] == [
        f"DELETE {base}/reactions/👍",
        f"DELETE {base}/reactions/<:wave:5>/users/{MARA_ID}",
        f"DELETE {base}/reactions/👍/all",
        f"DELETE {base}/reactions",
        f"POST {base}/pin",
        f"DELETE {base}/pin",
    ]
    assert server.requests[-1].content_type is None
    assert server.requests[-2].content_type is None


async def test_typing(server: FakeVeiled, lane: veiled.TextLane, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veiled.typing_indicator.REPEAT_SECONDS", 0.01)
    route = f"POST /lanes/{LANE_ID}/typing"
    server.reply(route, {"success": True})
    await lane.typing()
    assert server.routes().count(route) == 1
    async with lane.typing():
        await eventually(lambda: server.routes().count(route) >= 3)


async def test_client_allowed_mentions(server: FakeVeiled) -> None:
    server.reply(SEND, {"message": message_data(MESSAGE_ID)})
    client = RecordingClient(server, allowed_mentions=veiled.AllowedMentions.none())
    async with running(client):
        lane = client.get_lane(LANE_ID)
        assert isinstance(lane, veiled.TextLane)
        await lane.send("hi")
        assert sent(server)["allowed_mentions"] == {"parse": [], "replied_user": False}
        await lane.send("hi", allowed_mentions=veiled.AllowedMentions(users=[veiled.Object(MARA_ID)]))
        assert sent(server)["allowed_mentions"] == {
            "parse": [],
            "replied_user": False,
            "users": [str(MARA_ID)],
        }


async def test_attachment_download_sends_no_token(
    server: FakeVeiled, lane: veiled.TextLane, tmp_path: Path
) -> None:
    server.reply("GET /attachments/9/view", b"data")
    attachment = {"id": "9", "filename": "SPOILER_a.png", "url": "/api/v1/attachments/9/view?hm=1", "size": 4}
    server.reply(SEND, {"message": message_data(MESSAGE_ID, attachments=[attachment])})
    (found,) = (await lane.send("x")).attachments
    assert found.url == f"{server.url}/api/v1/attachments/9/view?hm=1"
    assert await found.save(tmp_path / "a.png") == 4
    assert (tmp_path / "a.png").read_bytes() == b"data"
    assert server.requests[-1].authorization is None
    assert server.requests[-1].query == {"hm": "1"}
    assert (await found.to_file()).filename == "SPOILER_a.png"
    server.reply("GET /attachments/9/view", b"", status=403)
    with pytest.raises(veiled.Forbidden):
        await found.read()
