"""Slash commands that time out, kick and ban members."""

import datetime
import os

import veiled
from veiled import app_commands


class Moderator(veiled.Client):
    def __init__(self) -> None:
        super().__init__(intents=veiled.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        await self.tree.sync()


client = Moderator()
tree = client.tree


@tree.command()
@app_commands.room_only()
@app_commands.default_permissions(moderate_members=True)
@app_commands.checks.has_permissions(moderate_members=True)
@app_commands.describe(member="Who must be quiet", minutes="For how long", reason="Why")
async def timeout(
    interaction: veiled.Interaction[Moderator],
    member: veiled.Member,
    minutes: app_commands.Range[int, 1, 40320],
    reason: str | None = None,
) -> None:
    """Stop a member from writing and speaking."""
    await member.timeout(datetime.timedelta(minutes=minutes), reason=reason)
    await interaction.response.send_message(f"{member} is quiet for {minutes} minutes.", ephemeral=True)


@tree.command()
@app_commands.room_only()
@app_commands.default_permissions(kick_members=True)
@app_commands.checks.has_permissions(kick_members=True)
@app_commands.describe(member="Who must leave", reason="Why")
async def kick(
    interaction: veiled.Interaction[Moderator], member: veiled.Member, reason: str | None = None
) -> None:
    """Remove a member from the room."""
    await member.kick(reason=reason)
    await interaction.response.send_message(f"{member} left the room.", ephemeral=True)


@tree.command()
@app_commands.room_only()
@app_commands.default_permissions(ban_members=True)
@app_commands.checks.has_permissions(ban_members=True)
@app_commands.describe(member="Who must stay away", days="Also delete messages of these days", reason="Why")
async def ban(
    interaction: veiled.Interaction[Moderator],
    member: veiled.Member,
    days: app_commands.Range[int, 0, 7] = 0,
    reason: str | None = None,
) -> None:
    """Ban a member from the room."""
    await member.ban(reason=reason, delete_message_days=days)
    await interaction.response.send_message(f"{member} is banned.", ephemeral=True)


@tree.error
async def on_error(interaction: veiled.Interaction[Moderator], error: app_commands.AppCommandError) -> None:
    cause = error.original if isinstance(error, app_commands.CommandInvokeError) else error
    if isinstance(cause, app_commands.MissingPermissions):
        text = "You do not have the permission for this command."
    elif isinstance(cause, veiled.HTTPException):
        text = f"Veiled refused this: {cause.text}"
    else:
        raise error
    await interaction.response.send_message(text, ephemeral=True)


if __name__ == "__main__":
    client.run(os.environ["VEILED_BOT_TOKEN"])
