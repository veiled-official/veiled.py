from __future__ import annotations

import asyncio
import re
from typing import Any

import pytest

import veiled
from veiled import ui

from .conftest import running
from .support.command_bot import SEND
from .support.fake_veiled import (
    LANE_ID,
    MARA_ID,
    ROLE_ID,
    FakeVeiled,
    message_data,
)
from .support.interactions import (
    CLICK_CALLBACK,
    COMMAND_CALLBACK,
    MARA_USER,
    SOURCE_ID,
    InteractionClient,
    source_message,
)

Inter = veiled.Interaction[Any]


class Panel(ui.View):
    def __init__(self, **options: Any) -> None:
        super().__init__(**options)
        self.log: list[Any] = []

    @ui.button(label="Yes", style=veiled.ButtonStyle.green, custom_id="yes")
    async def yes(self, interaction: Inter, button: ui.Button[Any]) -> None:
        self.log.append(button.label)
        button.disabled = True

    @ui.select(cls=ui.UserSelect, custom_id="who", max_values=2)
    async def who(self, interaction: Inter, select: ui.UserSelect[Any]) -> None:
        self.log.append(select.values)

    async def on_timeout(self) -> None:
        self.log.append("timeout")


async def send(client: InteractionClient, view: Any) -> veiled.Message:
    client.server.reply(SEND, {"message": message_data(SOURCE_ID)})
    lane = client.get_lane(LANE_ID)
    assert isinstance(lane, veiled.TextLane)
    return await lane.send("x", view=view)


async def test_a_view_handles_the_message_that_shows_it(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    async with running(client):
        view, other = Panel(), Panel()
        await send(client, view)
        body = client.bodies(SEND)[0]["components"]
        assert [[item["type"] for item in row["components"]] for row in body] == [[2], [5]]
        assert body[0]["components"][0] == {"type": 2, "style": 3, "label": "Yes", "custom_id": "yes"}
        assert view.is_dispatching()
        await client.click("yes")
        users = {str(MARA_ID): {**MARA_USER, "bot": False}}
        await client.click("who", kind=5, values=[str(MARA_ID)], resolved={"users": users})
        assert view.log[0] == "Yes"
        assert [user.name for user in view.log[1]] == ["mara"]
        assert view.yes.disabled  # type: ignore[attr-defined]
        assert not other.yes.disabled  # type: ignore[attr-defined]
        view.stop()
        assert await view.wait() is False
        await client.click("yes")
        assert len(view.log) == 2


async def test_a_view_times_out(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    async with running(client):
        view = Panel(timeout=0.01)
        await send(client, view)
        assert await asyncio.wait_for(view.wait(), 5) is True
        await asyncio.sleep(0)
        assert view.log == ["timeout"]
        assert view.is_finished()


async def test_an_edit_replaces_the_view(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    server.reply(f"PATCH /messages/{SOURCE_ID}", {"message": message_data(SOURCE_ID)})
    async with running(client):
        first, second = Panel(), Panel()
        message = await send(client, first)
        await message.edit(view=second)
        await client.click("yes")
        assert (first.log, second.log) == ([], ["Yes"])
        await message.edit(view=None)
        assert server.requests[-1].body == {"components": []}
        await client.click("yes")
        assert second.log == ["Yes"]


async def test_checks_and_errors(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    log: list[Any] = []

    class Guarded(ui.View):
        async def interaction_check(self, interaction: Inter, /) -> bool:
            log.append("check")
            return len(log) > 1

        async def on_error(self, interaction: Inter, error: Exception, item: ui.Item[Any], /) -> None:
            log.append((str(error), item.view is self))

        @ui.button(label="x", custom_id="x")
        async def fail(self, interaction: Inter, button: ui.Button[Any]) -> None:
            raise RuntimeError("no")

    async with running(client):
        await send(client, Guarded())
        await client.click("x")
        await client.click("x")
    assert log == ["check", "check", ("no", True)]


async def test_persistent_views(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    async with running(client):
        with pytest.raises(ValueError, match="persistent"):
            client.add_view(Panel())
        view = Panel(timeout=None)
        client.add_view(view)
        assert client.persistent_views == [view]
        await client.click("yes")
        assert view.log == ["Yes"]


class Counter(ui.DynamicItem[ui.Button[Any]], template=r"count:(?P<value>\d+)"):
    seen: list[Any]

    def __init__(self, value: int) -> None:
        self.value = value
        super().__init__(ui.Button(label=str(value), custom_id=f"count:{value}"))

    @classmethod
    async def from_custom_id(cls, interaction: Inter, item: ui.Item[Any], match: re.Match[str], /) -> Counter:
        return cls(int(match["value"]) + 1)

    async def callback(self, interaction: Inter) -> None:
        await interaction.response.edit_message(view=self.view)


async def test_dynamic_items_work_without_their_view(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    client.add_dynamic_items(Counter)
    buttons = [
        {"type": 2, "style": 2, "label": "4", "custom_id": "count:4"},
        {"type": 2, "style": 5, "label": "Site", "url": "https://veiled.lol"},
    ]
    stored = message_data(SOURCE_ID, components=[{"type": 1, "components": buttons}])
    server.reply(f"GET /lanes/{LANE_ID}/messages", {"messages": [stored]})
    async with running(client):
        await client.click("count:4")
        rows = client.bodies(CLICK_CALLBACK)[0]["components"]
        assert [item.get("custom_id") for item in rows[0]["components"]] == ["count:5", None]
        client.remove_dynamic_items(Counter)
        await client.click("count:4")
        assert len(client.bodies(CLICK_CALLBACK)) == 1
    with pytest.raises(ValueError, match="template"):
        Counter(1).custom_id = "other"


async def test_two_users_do_not_mix_their_values(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    results: list[list[str]] = []
    release = asyncio.Event()

    class Menu(ui.View):
        @ui.select(custom_id="menu", options=[veiled.SelectOption(label="a"), veiled.SelectOption(label="b")])
        async def menu(self, interaction: Inter, select: ui.Select[Any]) -> None:
            if select.values == ["a"]:
                await release.wait()
            else:
                release.set()
            results.append(select.values)

    async with running(client):
        await send(client, Menu())
        await asyncio.gather(
            client.click("menu", kind=3, values=["a"]), client.click("menu", kind=3, values=["b"])
        )
    assert sorted(results) == [["a"], ["b"]]


async def test_modals(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    log: list[Any] = []

    class Feedback(ui.Modal, title="Feedback"):
        name: ui.TextInput[Any] = ui.TextInput(label="Name", custom_id="name", max_length=20)
        rating: ui.Label[Any] = ui.Label(
            text="Rating",
            description="How was it?",
            component=ui.Select(custom_id="rating", options=[veiled.SelectOption(label="Good", value="1")]),
        )

        async def on_submit(self, interaction: Inter, /) -> None:
            rating = self.rating.component
            assert isinstance(rating, ui.Select)
            log.append((self.name.value, rating.values))

    @client.tree.command()
    async def feedback(interaction: Inter) -> None:
        await interaction.response.send_modal(Feedback(custom_id="feedback"))

    rows = [
        {"type": 1, "components": [{"type": 4, "custom_id": "name", "value": "Mara"}]},
        {"type": 18, "component": {"type": 3, "custom_id": "rating", "values": ["1"]}},
    ]
    async with running(client):
        await client.use("feedback")
        assert client.failures == []
        modal = client.bodies(COMMAND_CALLBACK)[0]["modal"]
        assert (modal["title"], modal["custom_id"]) == ("Feedback", "feedback")
        assert modal["components"][0]["components"][0]["label"] == "Name"
        assert modal["components"][1]["component"]["required"] is True
        await client.start_interaction(5, {"custom_id": "feedback", "components": rows})
        assert log == [("Mara", ["1"])]
        assert client.bodies(COMMAND_CALLBACK)[-1] == {"type": "defer", "ephemeral": False}


async def test_layouts(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    log: list[Any] = []

    class Box(ui.Container[Any]):
        text: ui.TextDisplay[Any] = ui.TextDisplay("Hello")
        row: ui.ActionRow[Any] = ui.ActionRow()  # type: ignore[assignment]

        @row.button(label="In the box", custom_id="box")
        async def inside(self, interaction: Inter, button: ui.Button[Any]) -> None:
            log.append(("box", isinstance(self, Box), button.view is layout))

    class Layout(ui.LayoutView):
        box = Box(accent_color=0xFF0000)
        row: ui.ActionRow[Any] = ui.ActionRow()

        @row.select(cls=ui.RoleSelect, custom_id="role")
        async def role(self, interaction: Inter, select: ui.RoleSelect[Any]) -> None:
            log.append((self is layout, select.values[0].id))

    layout = Layout()
    assert layout.box is not Layout.box
    assert layout.total_children_count == 6
    async with running(client):
        await send(client, layout)
        await client.click("box")
        await client.click("role", kind=6, values=[str(ROLE_ID)])
        assert log == [("box", True, True), (True, ROLE_ID)]


async def test_components_survive_the_way_back(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    layout = ui.LayoutView()
    layout.add_item(
        ui.Container(
            ui.Section("Text", accessory=ui.Thumbnail("https://veiled.lol/a.png", description="A")),
            ui.Separator(spacing=veiled.SeparatorSpacing.large),
            ui.MediaGallery(veiled.MediaGalleryItem("https://veiled.lol/b.png", spoiler=True)),
            ui.File(veiled.File(b"x", "x.txt")),
            ui.ActionRow(ui.Button(label="Site", url="https://veiled.lol")),
            ui.ActionRow(ui.LaneSelect(custom_id="lane", lane_types=[veiled.LaneType.text])),
            accent_color=5,
        )
    )
    body = layout.to_components()
    assert body[0]["components"][3]["file"] == {"url": "attachment://x.txt"}
    assert body[0]["components"][5]["components"][0]["channel_types"] == [0]
    async with running(client):
        lane = client.get_lane(LANE_ID)
        assert isinstance(lane, veiled.TextLane)
        message = await client._state.create_message(lane, message_data(1, components=body))
    assert ui.LayoutView.from_message(message).to_components() == body
    with pytest.raises(ValueError, match="LayoutView"):
        ui.View.from_message(message)


async def test_wrong_items_fail_early(server: FakeVeiled) -> None:
    view = ui.View()
    for _ in range(25):
        view.add_item(ui.Button(label="x"))
    with pytest.raises(ValueError, match="no space"):
        view.add_item(ui.Button(label="x"))
    with pytest.raises(TypeError, match="LayoutView"):
        ui.View().add_item(ui.TextDisplay("x"))
    with pytest.raises(TypeError, match="ActionRow"):
        ui.LayoutView().add_item(ui.Button(label="x"))
    with pytest.raises(TypeError, match="Modal"):
        ui.Modal(title="x").add_item(ui.Button(label="x"))
    with pytest.raises(TypeError, match="not both"):
        ui.Button(url="https://veiled.lol", custom_id="x")
    with pytest.raises(AttributeError, match="LaneSelect"):
        ui.ChannelSelect  # noqa: B018
    with pytest.raises(AttributeError, match="does not support"):
        ui.FileUpload  # noqa: B018
    client = InteractionClient(server)
    async with running(client):
        with pytest.raises(TypeError, match="view must be"):
            await send(client, ui.Modal(title="x"))


def test_rows_keep_their_order() -> None:
    view = ui.View()
    view.add_item(ui.Button(label="auto"))
    view.add_item(ui.Button(label="last", row=4))
    view.add_item(ui.Select(options=[veiled.SelectOption(label="x")], row=0))
    rows = view.to_components()
    assert [[item.get("label") for item in row["components"]] for row in rows] == [[None], ["auto"], ["last"]]


async def test_a_private_message_keeps_its_view(server: FakeVeiled) -> None:
    client = InteractionClient(server)
    server.reply(COMMAND_CALLBACK, {"acknowledged": True, "ephemeral": True})
    view = Panel()

    @client.tree.command()
    async def test(interaction: Inter) -> None:
        await interaction.response.send_message("x", view=view, ephemeral=True)

    async with running(client):
        await client.use("test")
        key = next(iter(client._state.views._sent))
        await client.click("yes", message=source_message(id=key, flags=64))
        assert view.log == ["Yes"]
