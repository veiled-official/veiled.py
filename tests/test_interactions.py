from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

import veiled

from .conftest import running
from .support.fake_veiled import LANE_ID, FakeVeiled, message_data
from .support.interactions import (
    CLICK_CALLBACK,
    CLICK_FOLLOWUPS,
    COMMAND_CALLBACK,
    COMMAND_FOLLOWUPS,
    COMMAND_ID,
    COMMAND_RESPONSE,
    REPLY_ID,
    SOURCE_ID,
    InteractionClient,
    source_message,
)

Inter = veiled.Interaction[Any]
Action = Callable[[Inter], Awaitable[Any]]


class Button(veiled.ui.View):
    def __init__(self, action: Action) -> None:
        super().__init__(timeout=None)
        self.action = action

    @veiled.ui.button(label="Go", custom_id="go")
    async def go(self, interaction: Inter, button: veiled.ui.Button[Any]) -> None:
        await self.action(interaction)


async def run_command(server: FakeVeiled, action: Action) -> InteractionClient:
    client = InteractionClient(server)

    @client.tree.command()
    async def test(interaction: Inter) -> None:
        await action(interaction)

    async with running(client):
        await client.use("test")
    if client.failures:
        raise client.error().original
    return client


async def run_click(server: FakeVeiled, action: Action, **data: Any) -> InteractionClient:
    client = InteractionClient(server)
    errors: list[Exception] = []

    class Failing(Button):
        async def on_error(self, interaction: Inter, error: Exception, item: Any, /) -> None:
            errors.append(error)

    async with running(client):
        client.add_view(Failing(action))
        await client.click("go", **data)
    if errors:
        raise errors[0]
    return client


async def test_a_public_answer_is_a_message(server: FakeVeiled) -> None:
    async def action(interaction: Inter) -> None:
        assert not interaction.response.is_done()
        answer = await interaction.response.send_message("hi", embed=veiled.Embed(title="T"))
        assert answer.message_id == REPLY_ID
        assert isinstance(answer.resource, veiled.Message)
        assert await interaction.original_response() is answer.resource
        with pytest.raises(veiled.InteractionResponded):
            await interaction.response.defer()
        server.reply(f"PATCH /messages/{REPLY_ID}", {"message": message_data(REPLY_ID, "new")})
        edited = await interaction.edit_original_response(content="new")
        assert edited.id == REPLY_ID
        server.reply(f"DELETE /messages/{REPLY_ID}", None)
        await interaction.delete_original_response()

    client = await run_command(server, action)
    assert client.bodies(COMMAND_CALLBACK) == [
        {"type": "reply", "content": "hi", "embeds": [{"title": "T"}], "ephemeral": False}
    ]


async def test_a_private_answer(server: FakeVeiled) -> None:
    server.reply(COMMAND_CALLBACK, {"acknowledged": True, "ephemeral": True, "uploadFailures": []})

    async def action(interaction: Inter) -> None:
        answer = await interaction.response.send_message("psst", ephemeral=True)
        message = answer.resource
        assert isinstance(message, veiled.EphemeralMessage)
        assert (message.id, message.content, answer.is_ephemeral()) == (COMMAND_ID, "psst", True)
        server.reply(f"PATCH {COMMAND_RESPONSE}", {"content": "new"})
        await message.edit(content="new")
        assert message.content == "new"
        server.reply(f"GET {COMMAND_RESPONSE}", {"content": "loaded", "embeds": [{"title": "x"}]})
        assert (await message.fetch()).embeds[0].title == "x"
        server.reply(f"DELETE {COMMAND_RESPONSE}", None)
        await interaction.delete_original_response()

    await run_command(server, action)


async def test_the_first_message_completes_a_deferral(server: FakeVeiled) -> None:
    async def action(interaction: Inter) -> None:
        await interaction.response.defer()
        with pytest.raises(veiled.ClientException, match="no original response"):
            await interaction.original_response()
        with pytest.raises(veiled.ClientException, match="visible to everyone"):
            await interaction.followup.send("secret", ephemeral=True)
        first = await interaction.followup.send("one")
        assert await interaction.original_response() is first
        answer = {"interactionId": COMMAND_ID, "message": message_data(REPLY_ID + 1)}
        server.reply(COMMAND_FOLLOWUPS, answer)
        assert (await interaction.followup.send("two")).id == REPLY_ID + 1
        server.reply(COMMAND_FOLLOWUPS, {"interactionId": "999", "ephemeral": True})
        private = await interaction.followup.send("three", ephemeral=True)
        assert private.id == "999"
        server.reply("DELETE /interactions/commands/999/response", None)
        await interaction.followup.delete_message("999")

    client = await run_command(server, action)
    assert client.bodies(COMMAND_CALLBACK) == [
        {"type": "defer", "ephemeral": False},
        {"type": "reply", "content": "one", "ephemeral": False},
    ]
    assert client.bodies(COMMAND_FOLLOWUPS) == [
        {"type": "reply", "content": "two", "ephemeral": False},
        {"type": "reply", "content": "three", "ephemeral": True},
    ]


async def test_a_private_deferral_keeps_the_answer_private(server: FakeVeiled) -> None:
    async def action(interaction: Inter) -> None:
        await interaction.response.defer(ephemeral=True)
        message = await interaction.edit_original_response(content="done")
        assert isinstance(message, veiled.EphemeralMessage)

    client = await run_command(server, action)
    assert client.bodies(COMMAND_CALLBACK)[1] == {"type": "reply", "content": "done", "ephemeral": True}


async def test_missing_files_raise(server: FakeVeiled) -> None:
    server.reply("POST /uploads/staged", {"id": "5"})

    async def action(interaction: Inter) -> None:
        with pytest.raises(veiled.IncompleteUpload):
            await interaction.response.send_message(file=veiled.File(b"x", "x.txt"))
        assert interaction.response.is_done()

    await run_command(server, action)


async def test_a_failed_answer_can_be_repeated(server: FakeVeiled) -> None:
    async def action(interaction: Inter) -> None:
        with pytest.raises(veiled.ClientException, match="before you follow up"):
            await interaction.followup.send("early")
        server.reply_once(COMMAND_CALLBACK, {"error": "Too long"}, status=400)
        with pytest.raises(veiled.HTTPException):
            await interaction.response.send_message("x" * 3000)
        await interaction.response.send_message("ok")

    await run_command(server, action)


async def test_a_click_can_edit_its_message(server: FakeVeiled) -> None:
    server.reply(CLICK_CALLBACK, {"acknowledged": True, "updated": True})

    async def action(interaction: Inter) -> None:
        assert interaction.message is not None
        answer = await interaction.response.edit_message(content="new", view=None)
        assert answer.message_id == SOURCE_ID
        server.reply(f"GET /lanes/{LANE_ID}/messages", {"messages": [message_data(SOURCE_ID, "new")]})
        assert (await interaction.original_response()).content == "new"
        server.reply(CLICK_FOLLOWUPS, {"message": message_data(REPLY_ID), "messageId": str(REPLY_ID)})
        await interaction.followup.send("more")

    client = await run_click(server, action)
    assert client.bodies(CLICK_CALLBACK) == [{"type": "update", "content": "new", "components": []}]
    assert client.bodies(CLICK_FOLLOWUPS) == [{"content": "more", "ephemeral": False}]


async def test_a_click_can_defer(server: FakeVeiled) -> None:
    async def action(interaction: Inter) -> None:
        answer = await interaction.response.defer()
        assert answer.type is veiled.InteractionResponseType.deferred_message_update
        await interaction.edit_original_response(content="later")

    client = await run_click(server, action)
    assert [body["type"] for body in client.bodies(CLICK_CALLBACK)] == ["defer", "update"]


async def test_a_click_on_a_private_message(server: FakeVeiled) -> None:
    async def action(interaction: Inter) -> None:
        assert isinstance(interaction.message, veiled.EphemeralMessage)
        assert interaction.message.content == "old"
        await interaction.response.edit_message(content="new")
        assert interaction.message.content == "new"
        server.reply("PATCH /interactions/commands/77/response", {})
        await interaction.edit_original_response(content="newer")

    message = source_message(id="77", flags=64, content="old", embeds=[], components=[], attachments=[])
    await run_click(server, action, message=message)


async def test_commands_cannot_edit_a_message_they_do_not_have(server: FakeVeiled) -> None:
    async def action(interaction: Inter) -> None:
        with pytest.raises(veiled.ClientException, match="does not come from a message"):
            await interaction.response.edit_message(content="x")
        with pytest.raises(veiled.ClientException, match="autocomplete"):
            await interaction.response.autocomplete([])
        with pytest.raises(TypeError, match="allowed_mentions"):
            await interaction.response.send_message(
                "x",
                allowed_mentions=None,  # type: ignore[call-arg]
            )

    await run_command(server, action)


async def test_the_default_for_mentions_gives_a_warning(
    server: FakeVeiled, caplog: pytest.LogCaptureFixture
) -> None:
    client = InteractionClient(server, allowed_mentions=veiled.AllowedMentions.none())

    @client.tree.command()
    async def test(interaction: Inter) -> None:
        await interaction.response.send_message("x")

    async with running(client):
        await client.use("test")
    assert "no allowed_mentions" in caplog.text


async def test_the_token_stays_private(server: FakeVeiled) -> None:
    async def action(interaction: Inter) -> None:
        assert "secret" not in repr(interaction)
        assert not hasattr(interaction, "token")
        assert interaction.expires_at > interaction.created_at
        assert not interaction.is_expired()

    await run_command(server, action)
