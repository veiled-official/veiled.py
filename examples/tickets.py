"""A ticket button, a form, and a private thread for each ticket.

The buttons also work after a restart of the bot.
"""

import os
import re
from typing import Any

import veiled
from veiled import app_commands, ui


class CloseButton(ui.DynamicItem[ui.Button[Any]], template=r"ticket:close:(?P<thread>[0-9]+)"):
    def __init__(self, thread_id: int) -> None:
        super().__init__(ui.Button(label="Close the ticket", custom_id=f"ticket:close:{thread_id}"))
        self.thread_id = thread_id

    @classmethod
    async def from_custom_id(
        cls, interaction: veiled.Interaction[Any], item: ui.Item[Any], match: re.Match[str], /
    ) -> "CloseButton":
        return cls(int(match["thread"]))

    async def callback(self, interaction: veiled.Interaction[Any]) -> None:
        if interaction.room is None:
            return
        await interaction.response.defer(ephemeral=True)
        thread = await interaction.room.fetch_thread(self.thread_id)
        await interaction.followup.send("This ticket is closed.", ephemeral=True)
        await thread.edit(archived=True)


class TicketForm(ui.Modal, title="Open a ticket"):
    problem = ui.TextInput[Any](
        label="What is the problem?", style=veiled.TextStyle.paragraph, max_length=1000
    )

    async def on_submit(self, interaction: veiled.Interaction[Any]) -> None:
        lane = interaction.lane
        if not isinstance(lane, veiled.TextLane):
            await interaction.response.send_message("Tickets need a text lane.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        nobody = veiled.AllowedMentions.none()
        starter = await lane.send(f"Ticket of {interaction.user}", allowed_mentions=nobody)
        thread = await starter.create_thread(name=f"Ticket of {interaction.user}", private=True)
        await thread.add_user(interaction.user)
        view = ui.View(timeout=None)
        view.add_item(CloseButton(thread.id))
        await thread.send(self.problem.value, view=view, allowed_mentions=nobody)
        await interaction.followup.send(f"Your ticket is open: {thread.name}", ephemeral=True)


class TicketPanel(ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @ui.button(label="Open a ticket", style=veiled.ButtonStyle.primary, custom_id="ticket:open")
    async def open_ticket(self, interaction: veiled.Interaction[Any], button: ui.Button[Any]) -> None:
        await interaction.response.send_modal(TicketForm())


class Tickets(veiled.Client):
    def __init__(self) -> None:
        super().__init__(intents=veiled.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        self.add_view(TicketPanel())
        self.add_dynamic_items(CloseButton)
        await self.tree.sync()


client = Tickets()


@client.tree.command()
@app_commands.room_only()
@app_commands.default_permissions(manage_room=True)
async def tickets(interaction: veiled.Interaction[Tickets]) -> None:
    """Post the ticket button in this lane."""
    await interaction.response.send_message("Do you need help?", view=TicketPanel())


if __name__ == "__main__":
    client.run(os.environ["VEILED_BOT_TOKEN"])
