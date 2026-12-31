from __future__ import annotations

import io
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest

import veiled

from .conftest import EventLog, eventually, running
from .support.fake_veiled import (
    CREATED_AT,
    LANE_ID,
    MARA,
    MARA_ID,
    ROLE_ID,
    ROOM_ID,
    FakeVeiled,
    message_data,
    snowflake,
)
from .support.rooms import bodies, text_lane

INVITES = f"/rooms/{ROOM_ID}/invites"
HOOK_ID = snowflake(90)
SECRET = "very-secret-token"
SEND = f"POST /bots/webhooks/{HOOK_ID}/messages"
EVENTS = ("invite_create", "invite_update", "invite_delete", "webhooks_update")


def invite_data(**extra: Any) -> dict[str, Any]:
    return {
        "id": "1",
        "roomId": str(ROOM_ID),
        "laneId": str(LANE_ID),
        "code": "abc",
        "inviterId": str(MARA_ID),
        "maxUses": 5,
        "uses": 1,
        "maxAge": None,
        "temporary": False,
        "roleIds": [str(ROLE_ID)],
        "createdAt": CREATED_AT,
        "expiresAt": None,
        **extra,
    }


def webhook_data(**extra: Any) -> dict[str, Any]:
    fields = {"name": "News", "avatarUrl": None, "creatorId": str(MARA_ID), "createdAt": CREATED_AT}
    return {"id": str(HOOK_ID), "laneId": str(LANE_ID), **fields, **extra}


@pytest.fixture
async def client(server: FakeVeiled) -> AsyncIterator[EventLog]:
    found = EventLog(server, *EVENTS)
    async with running(found):
        yield found


@pytest.fixture
async def webhook(client: EventLog, server: FakeVeiled) -> veiled.Webhook:
    answer = {"webhook": webhook_data(), "webhookUrl": f"/api/v1/webhooks/{HOOK_ID}/{SECRET}"}
    server.reply(f"POST /lanes/{LANE_ID}/webhooks", answer, status=201)
    return await text_lane(client).create_webhook(name="News")


async def test_create_and_list_invites(client: EventLog, server: FakeVeiled) -> None:
    server.reply(f"POST {INVITES}", {"invite": invite_data()}, status=201)
    server.reply(f"GET {INVITES}", {"invites": [invite_data()], "invitesPaused": False})
    server.reply("DELETE /invites/abc", {"success": True})
    room, lane = client.rooms[0], text_lane(client)
    invite = await lane.create_invite(max_age=60, max_uses=5, roles=[veiled.Object(ROLE_ID)])
    assert bodies(server, f"POST {INVITES}") == [
        {
            "maxAge": 60,
            "maxUses": 5,
            "temporary": False,
            "roleIds": [str(ROLE_ID)],
            "laneId": str(LANE_ID),
        }
    ]
    assert (invite.url, invite.lane, invite.room) == ("https://veiled.lol/abc", lane, room)
    assert (invite.max_age, invite.uses, invite.role_ids) == (0, 1, [ROLE_ID])
    assert await room.invites() == [invite]
    await lane.invites()
    assert server.requests[-1].query == {"laneId": str(LANE_ID)}
    await invite.delete()


async def test_fetch_an_invite_of_another_room(client: EventLog, server: FakeVeiled) -> None:
    room = {"id": "5", "name": "Other", "description": "Hello", "icon": None, "banner": None}
    inviter = {"username": "mara", "displayName": "Mara", "avatar": None}
    data = {"Room": room, "inviter": inviter, "alreadyMember": False, "laneId": None, "onlineCount": 1}
    server.reply("GET /invites/abc", {"invite": data})
    invite = await client.fetch_invite("https://veiled.lol/abc")
    assert isinstance(invite.room, veiled.PartialInviteRoom)
    assert (invite.code, invite.room.name, invite.role_ids, invite.lane) == ("abc", "Other", None, None)
    assert (invite.max_age, invite.max_uses, invite.temporary, invite.inviter) == (None, None, None, None)


async def test_invite_and_webhook_events(client: EventLog, server: FakeVeiled) -> None:
    for name in ("INVITE_CREATE", "INVITE_UPDATE", "INVITE_DELETE"):
        await server.emit(name, {**invite_data(), "inviteId": "1", "inviter": MARA})
    event = {"roomId": str(ROOM_ID), "laneId": str(LANE_ID), "webhookId": str(HOOK_ID)}
    await server.emit("WEBHOOK_UPDATE", event)
    await eventually(lambda: len(client.log) == 4)
    assert sorted(client.logged()) == sorted(EVENTS)
    assert next(args[0] for name, args in client.log if name == "invite_create").code == "abc"
    assert next(args[0] for name, args in client.log if name == "webhooks_update") == text_lane(client)


async def test_the_address_of_a_webhook_is_a_secret(
    client: EventLog, server: FakeVeiled, webhook: veiled.Webhook
) -> None:
    assert webhook.url == f"{server.url}/api/v1/webhooks/{HOOK_ID}/{SECRET}"
    assert SECRET not in repr(webhook)
    server.reply(f"GET /lanes/{LANE_ID}/webhooks", {"webhooks": [webhook_data()]})
    [listed] = await text_lane(client).webhooks()
    assert (listed, listed.url) == (webhook, None)


async def test_send_with_a_webhook(client: EventLog, server: FakeVeiled, webhook: veiled.Webhook) -> None:
    author = {"id": f"webhook:{HOOK_ID}", "username": "Bee", "avatar": None, "isWebhook": True}
    server.reply(SEND, {"message": message_data(1, author=author, webhookId=str(HOOK_ID))})
    message = await webhook.send("hi", username="Bee", embed=veiled.Embed(title="x"))
    assert bodies(server, SEND)[0].keys() == {"content", "username", "embeds"}
    assert (message.author.name, message.lane, message.webhook_id) == ("Bee", text_lane(client), HOOK_ID)
    files = [veiled.File(io.BytesIO(b"1"), "a.txt"), veiled.File(io.BytesIO(b"2"), "b.png", description="B")]
    await webhook.send("files", files=files)
    payload, first, second = bodies(server, SEND)[1]
    assert json.loads(payload[3]) == {"content": "files", "attachments": [{"id": 1, "description": "B"}]}
    assert (payload[0], first) == ("payload_json", ("files[0]", "a.txt", "text/plain", b"1"))
    assert second == ("files[1]", "b.png", "image/png", b"2")


async def test_change_a_webhook(client: EventLog, server: FakeVeiled, webhook: veiled.Webhook) -> None:
    path = f"/webhooks/{HOOK_ID}"
    server.reply(f"PATCH {path}", {"webhook": webhook_data(name="Old")})
    server.reply(f"POST {path}/token", {"webhook": webhook_data(), "webhookUrl": f"/api/v1{path}/fresh"})
    server.reply(f"GET {path}", {"webhook": webhook_data()})
    server.reply(f"DELETE {path}", None)
    changed = await webhook.edit(name="Old", avatar_url=None, lane=text_lane(client))
    assert bodies(server, f"PATCH {path}") == [{"name": "Old", "avatarUrl": None, "laneId": str(LANE_ID)}]
    assert (changed.name, changed.url) == ("Old", webhook.url)
    fresh = await webhook.reset_url()
    assert fresh.url is not None
    assert fresh.url.endswith("/fresh")
    assert (await client.fetch_webhook(HOOK_ID)).lane == text_lane(client)
    with pytest.raises(TypeError):
        await webhook.edit()
    await webhook.delete()
