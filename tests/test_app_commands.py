from __future__ import annotations

import enum
from typing import Any, Literal

import pytest

import veiled
from veiled import app_commands

from .conftest import running
from .support.fake_veiled import (
    LANE_ID,
    MARA_ID,
    ROLE_ID,
    ROOM_ID,
    FakeVeiled,
    message_data,
    snowflake,
)
from .support.interactions import (
    COMMAND_CALLBACK,
    COMMAND_ID,
    MARA_USER,
    InteractionClient,
    interaction_payload,
    option,
)

Inter = veiled.Interaction[Any]
COMMANDS = "PUT /bots/@me/commands"


class Size(enum.Enum):
    small = 1
    large = 2


class Upper(app_commands.Transformer):
    async def transform(self, interaction: Inter, value: str, /) -> str:
        if value == "bad":
            raise ValueError("bad text")
        return value.upper()


def stored(name: str, room: bool = False) -> dict[str, Any]:
    return {
        "id": str(snowflake(90)),
        "scope": "room" if room else "global",
        "roomId": str(ROOM_ID) if room else None,
        "commandType": 1,
        "version": 2,
        "name": name,
        "description": "A command",
        "options": [{"type": 3, "name": "text", "description": "Text", "required": True}],
    }


async def test_a_command_becomes_the_format_of_veiled(server: FakeVeiled) -> None:
    client = InteractionClient(server)

    @client.tree.command()
    @app_commands.describe(text="What to say", size="How big")
    @app_commands.rename(text="message")
    @app_commands.default_permissions(manage_messages=True)
    async def say(  # noqa: PLR0917
        interaction: Inter,
        size: Size | None,
        text: app_commands.Range[str, 1, 20],
        mode: Literal["loud", "quiet"] = "quiet",
        lane: veiled.TextLane | None = None,
        target: veiled.User | veiled.Role | None = None,
    ) -> None:
        """Say something.

        More text.
        """

    body = say.to_dict()
    assert body["name"] == "say"
    assert body["description"] == "Say something."
    assert body["default_member_permissions"] == str(1 << 13)
    assert [item["name"] for item in body["options"]] == ["message", "size", "mode", "lane", "target"]
    assert [item["type"] for item in body["options"]] == [3, 4, 3, 7, 9]
    assert [item["required"] for item in body["options"]] == [True, False, False, False, False]
    assert body["options"][0]["min_length"] == 1
    assert body["options"][0]["description"] == "What to say"
    assert body["options"][1]["choices"] == [{"name": "small", "value": 1}, {"name": "large", "value": 2}]
    assert body["options"][3]["channel_types"] == [0]


async def test_values_become_objects(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    seen: list[Any] = []

    @client.tree.command()
    async def give(  # noqa: PLR0917
        interaction: Inter,
        user: veiled.User,
        role: veiled.Role,
        lane: veiled.TextLane,
        size: Size,
        ratio: float,
        text: app_commands.Transform[str, Upper],
        file: veiled.Attachment,
        note: str = "none",
    ) -> None:
        seen.extend([user, role, lane, size, ratio, text, file, note])
        await interaction.response.send_message(await file.read())

    attachment = f"/api/v1/interactions/commands/{COMMAND_ID}/attachments/{snowflake(5)}"
    server.reply(f"GET {attachment.removeprefix('/api/v1')}", b"data")
    async with running(client):
        await client.use(
            "give",
            option("user", 6, str(MARA_ID)),
            option("role", 8, str(ROLE_ID)),
            option("lane", 7, str(LANE_ID)),
            option("size", 4, 2),
            option("ratio", 10, 1),
            option("text", 3, "hello"),
            option("file", 11, str(snowflake(5))),
            resolved={
                "users": {str(MARA_ID): {**MARA_USER, "bot": True}},
                "attachments": {
                    str(snowflake(5)): {
                        "id": str(snowflake(5)),
                        "filename": "a.txt",
                        "size": 4,
                        "content_type": "text/plain",
                        "url": attachment,
                    }
                },
            },
        )
        assert client.failures == []
        assert seen[0].id == MARA_ID
        assert seen[0].bot
        assert seen[1] is client.rooms[0].get_role(ROLE_ID)
        assert seen[2] is client.get_lane(LANE_ID)
        assert seen[3:6] == [Size.large, 1.0, "HELLO"]
        assert isinstance(seen[4], float)
        assert seen[6].content_type == "text/plain"
        assert seen[7] == "none"
        download = next(seen for seen in server.requests if "attachments" in seen.route)
        assert download.authorization is not None
        assert [command.name for command in client.completed] == ["give"]


async def test_groups_and_checks(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    log: list[str] = []

    class Tags(app_commands.Group, name="tag", description="Tags"):
        async def interaction_check(self, interaction: Inter, /) -> bool:
            log.append("group check")
            return True

        async def on_error(self, interaction: Inter, error: app_commands.AppCommandError, /) -> None:
            log.append(type(error).__name__)

        @app_commands.command()
        async def add(self, interaction: Inter, name: str) -> None:
            log.append(f"add {name} {isinstance(self, Tags)}")

        @app_commands.command()
        @app_commands.checks.has_role("admin")
        async def drop(self, interaction: Inter) -> None:
            log.append("drop")

    client.tree.add_command(Tags())
    body = client.tree.get_commands()[0].to_dict()
    assert [(item["type"], item["name"]) for item in body["options"]] == [(1, "add"), (1, "drop")]
    async with running(client):
        await client.use("tag", option("add", 1, options=[option("name", 3, "x")]))
        await client.use("tag", option("drop", 1))
        await client.use("tag", option("lost", 1))
    assert log == ["group check", "add x True", "group check", "MissingRole"]
    assert [type(error).__name__ for error in client.failures] == ["MissingRole", "CommandNotFound"]


async def test_checks_and_cooldowns(server: FakeVeiled) -> None:
    client = InteractionClient(server)

    @client.tree.command()
    @app_commands.checks.cooldown(1, 60)
    @app_commands.checks.has_any_role(ROLE_ID, "other")
    async def once(interaction: Inter) -> None:
        pass

    @client.tree.command()
    @app_commands.check(lambda interaction: False)
    async def never(interaction: Inter) -> None:
        raise AssertionError

    @client.tree.command()
    async def broken(interaction: Inter, text: app_commands.Transform[str, Upper]) -> None:
        raise RuntimeError("broken")

    async with running(client):
        await client.use("once")
        await client.use("once")
        assert isinstance(client.error(), app_commands.CommandOnCooldown)
        await client.use("never")
        assert isinstance(client.error(), app_commands.CheckFailure)
        await client.use("broken", option("text", 3, "x"))
        assert isinstance(client.error().original, RuntimeError)
        await client.use("broken", option("text", 3, "bad"))
        assert isinstance(client.error(), app_commands.TransformerError)
        await client.use("broken")
        assert isinstance(client.error(), app_commands.CommandSignatureMismatch)
        await client.use("once", option("extra", 3, "x"))
        await client.use("missing")
        assert isinstance(client.failures[-1], app_commands.CommandNotFound)
        assert len(client.completed) == 1


async def test_permission_check_loads_the_lane(server: FakeVeiled) -> None:
    client = InteractionClient(server)

    @client.tree.command()
    @app_commands.checks.has_permissions(manage_messages=True)
    async def purge(interaction: Inter) -> None:
        pass

    server.reply(f"GET /rooms/{ROOM_ID}/members/{MARA_ID}/permissions", {"permissions": "1024", "roles": []})
    server.reply(f"GET /lanes/{LANE_ID}/permission-overwrites", {"overwrites": []})
    async with running(client):
        await client.use("purge")
        assert client.error().missing_permissions == ["manage_messages"]


async def test_context_menus(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    targets: list[Any] = []

    @client.tree.context_menu(name="Show User")
    async def show_user(interaction: Inter, user: veiled.User) -> None:
        targets.append(user)

    @client.tree.context_menu(name="Show Message")
    async def show_message(interaction: Inter, message: veiled.Message) -> None:
        targets.append(message)

    assert show_user.to_dict() == {
        "type": 2,
        "name": "Show User",
        "default_member_permissions": None,
    }
    server.reply(f"GET /users/{MARA_ID}", {"id": str(MARA_ID), "username": "mara", "isBot": True})
    server.reply(f"GET /lanes/{LANE_ID}/messages", {"messages": [message_data(snowflake(60), "hey")]})
    message = {"id": str(snowflake(60)), "channel_id": str(LANE_ID)}
    async with running(client):
        await client.use("Show User", type=2, target_id=str(MARA_ID))
        await client.use(
            "Show Message",
            type=3,
            target_id=str(snowflake(60)),
            resolved={"messages": {str(snowflake(60)): message}},
        )
        assert client.failures == []
        assert targets[0].id == MARA_ID
        assert targets[1].content == "hey"


async def test_autocomplete(server: FakeVeiled) -> None:
    client = InteractionClient(server)

    @client.tree.command()
    async def fruit(interaction: Inter, kind: str, name: str = "") -> None:
        pass

    @fruit.autocomplete("name")
    async def suggest(interaction: Inter, current: str) -> list[app_commands.Choice[str]]:
        assert interaction.namespace is not None
        return [app_commands.Choice(name=f"{interaction.namespace.kind} {current}", value=current)]

    assert fruit.to_dict()["options"][1]["autocomplete"] is True
    async with running(client):
        data = {
            "id": "1",
            "name": "fruit",
            "type": 1,
            "options": [option("kind", 3, "red"), option("name", 3, "ap", focused=True)],
        }
        await client.start_interaction(4, data)
        assert client.bodies(COMMAND_CALLBACK) == [
            {"type": "autocomplete", "choices": [{"name": "red ap", "value": "ap"}]}
        ]
        assert client.completed == []


async def test_choices(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    picked: list[Any] = []

    @client.tree.command()
    @app_commands.choices(color=[app_commands.Choice(name="Red", value="r")])
    async def paint(interaction: Inter, color: app_commands.Choice[str]) -> None:
        picked.append(color)

    async with running(client):
        await client.use("paint", option("color", 3, "r"))
        assert picked == [app_commands.Choice(name="Red", value="r")]


async def test_sync_and_fetch(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    room = veiled.Object(ROOM_ID)

    @client.tree.command(description="Global")
    async def ping(interaction: Inter) -> None:
        pass

    @client.tree.command(description="Room", room=room)
    async def pong(interaction: Inter) -> None:
        pass

    async with running(client):
        server.reply(COMMANDS, {"commands": [stored("ping"), stored("pong", room=True)]})
        found = await client.tree.sync(room=room)
        assert [(command.name, command.room_id) for command in found] == [("pong", ROOM_ID)]
        assert found[0].options[0].type is app_commands.AppCommandOptionType.string
        request = server.requests[-1]
        assert request.query == {"roomId": str(ROOM_ID)}
        assert [item["name"] for item in request.body] == ["pong"]
        client.tree.copy_global_to(room=room)
        await client.tree.sync(room=room)
        assert [item["name"] for item in server.requests[-1].body] == ["pong", "ping"]
        await client.tree.sync()
        assert server.requests[-1].query == {}
        server.reply(f"DELETE /bots/@me/commands/{snowflake(90)}", None, status=200)
        await found[0].delete()
        server.reply("GET /bots/@me/commands", {"commands": [stored("ping")]})
        assert (await client.tree.fetch_command(snowflake(90))).name == "ping"
        with pytest.raises(veiled.NotFound):
            await client.tree.fetch_command(5)
        server.reply(COMMANDS, {"error": "Bad name"}, status=400)
        with pytest.raises(app_commands.CommandSyncFailure, match="Bad name"):
            await client.tree.sync()


async def test_room_commands_win_over_global_commands(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    ran: list[str] = []

    @client.tree.command(name="hi")
    async def everywhere(interaction: Inter) -> None:
        ran.append("global")

    @client.tree.command(name="hi")
    @app_commands.rooms(ROOM_ID)
    async def here(interaction: Inter) -> None:
        ran.append("room")

    async with running(client):
        await client.use("hi")
        client.tree.clear_commands(room=veiled.Object(ROOM_ID))
        await client.use("hi")
    assert ran == ["room", "global"]


def test_wrong_commands_fail_early(server: FakeVeiled) -> None:
    async def untyped(interaction, value): ...  # type: ignore[no-untyped-def]

    async def many(interaction: Inter, *values: str) -> None: ...

    async def odd(interaction: Inter, value: dict[str, str]) -> None: ...

    async def picked(interaction: Inter, value: app_commands.Choice[str]) -> None: ...

    for function in (untyped, many, odd, picked):
        with pytest.raises(TypeError):
            app_commands.command()(function)
    with pytest.raises(ValueError, match="command name"):
        app_commands.command(name="Not Valid")(test_choices)
    with pytest.raises(veiled.UnsupportedFeature, match="nsfw"):
        app_commands.Group(name="x", nsfw=True)
    with pytest.raises(AttributeError, match="room_only"):
        app_commands.guild_only  # noqa: B018
    with pytest.raises(AttributeError, match="does not support"):
        app_commands.locale_str  # noqa: B018


async def test_names_are_unique_and_limited(server: FakeVeiled) -> None:
    client = InteractionClient(server)

    async def menu(interaction: Inter, user: veiled.User) -> None: ...

    for number in range(15):
        client.tree.add_command(app_commands.ContextMenu(name=f"Menu {number}", callback=menu))
    with pytest.raises(app_commands.CommandAlreadyRegistered):
        client.tree.add_command(app_commands.ContextMenu(name="Menu 1", callback=menu))
    with pytest.raises(app_commands.CommandLimitReached):
        client.tree.add_command(app_commands.ContextMenu(name="Menu 15", callback=menu))
    with pytest.raises(veiled.ClientException, match="already has"):
        app_commands.CommandTree(client)


async def test_direct_messages_are_not_handled_yet(
    server: FakeVeiled, caplog: pytest.LogCaptureFixture
) -> None:
    client = InteractionClient(server)
    async with running(client):
        payload = interaction_payload(2, {"name": "x", "type": 1}, guild_id=None)
        await client.server.emit("INTERACTION_CREATE", payload)
        await client.use("missing")
    assert "only in rooms" in caplog.text
    assert len(client.failures) == 1
