"""Full-featured open-source reference bot for Veiled.

Showcases slash commands, embeds, buttons/modals, moderation, AutoMod,
Soundboard, Polls, Audit Logs, and optional ``veilink`` voice playback.
"""

from __future__ import annotations

import datetime
import importlib
import os
from typing import Any

import veiled
from veiled import app_commands, ui

try:
    _veilink: Any = importlib.import_module("veilink")
except ModuleNotFoundError:
    _veilink = None


class FeedbackModal(ui.Modal, title="Submit Feedback"):
    summary = ui.TextInput[Any](label="Summary", max_length=100)
    details = ui.TextInput[Any](
        label="Details",
        style=veiled.TextStyle.paragraph,
        max_length=1000,
    )

    async def on_submit(self, interaction: veiled.Interaction[Any]) -> None:
        embed = veiled.Embed(
            title=f"Feedback: {self.summary.value}",
            description=self.details.value,
            color=veiled.Color(0x5865F2),
        )
        embed.set_footer(text=f"Submitted by {interaction.user}")
        await interaction.response.send_message(embed=embed, ephemeral=True)


class WelcomePanel(ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @ui.button(label="Open Feedback Form", style=veiled.ButtonStyle.primary, custom_id="ref:feedback")
    async def open_feedback(self, interaction: veiled.Interaction[Any], button: ui.Button[Any]) -> None:
        await interaction.response.send_modal(FeedbackModal())

    @ui.button(label="Server Info", style=veiled.ButtonStyle.secondary, custom_id="ref:info")
    async def server_info(self, interaction: veiled.Interaction[Any], button: ui.Button[Any]) -> None:
        room = interaction.room
        if room is None:
            await interaction.response.send_message("Use this inside a room.", ephemeral=True)
            return
        embed = veiled.Embed(title=room.name, color=veiled.Color.green())
        embed.add_field(name="Room ID", value=str(room.id), inline=True)
        embed.add_field(name="Lanes", value=str(len(room.lanes)), inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class ReferenceBot(veiled.Client):
    def __init__(self) -> None:
        intents = veiled.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        self.add_view(WelcomePanel())
        await self.tree.sync()

    async def on_ready(self) -> None:
        print(f"Reference bot ready as {self.user}")


bot = ReferenceBot()
tree = bot.tree


@tree.command()
async def panel(interaction: veiled.Interaction[ReferenceBot]) -> None:
    """Post an interactive embed with buttons and a feedback modal."""
    embed = veiled.Embed(
        title="Veiled Reference Bot",
        description="Use the buttons below to inspect the room or submit feedback.",
        color=veiled.Color(0x5865F2),
    )
    await interaction.response.send_message(embed=embed, view=WelcomePanel())


@tree.command()
@app_commands.room_only()
@app_commands.default_permissions(moderate_members=True)
@app_commands.describe(member="Member to mute", minutes="Duration in minutes", reason="Audit log reason")
async def timeout(
    interaction: veiled.Interaction[ReferenceBot],
    member: veiled.Member,
    minutes: app_commands.Range[int, 1, 40320],
    reason: str | None = None,
) -> None:
    """Temporarily time out a member."""
    await member.timeout(datetime.timedelta(minutes=minutes), reason=reason)
    await interaction.response.send_message(f"Timed out {member} for {minutes}m.", ephemeral=True)


@tree.command()
@app_commands.room_only()
@app_commands.default_permissions(kick_members=True)
@app_commands.describe(member="Member to kick", reason="Audit log reason")
async def kick(
    interaction: veiled.Interaction[ReferenceBot],
    member: veiled.Member,
    reason: str | None = None,
) -> None:
    """Kick a member from the room."""
    await member.kick(reason=reason)
    await interaction.response.send_message(f"Kicked {member}.", ephemeral=True)


@tree.command()
@app_commands.room_only()
@app_commands.default_permissions(ban_members=True)
@app_commands.describe(
    member="Member to ban", days="Delete message history (days)", reason="Audit log reason"
)
async def ban(
    interaction: veiled.Interaction[ReferenceBot],
    member: veiled.Member,
    days: app_commands.Range[int, 0, 7] = 0,
    reason: str | None = None,
) -> None:
    """Ban a member from the room."""
    await member.ban(delete_message_days=days, reason=reason)
    await interaction.response.send_message(f"Banned {member}.", ephemeral=True)


@tree.command(name="automod-list")
@app_commands.room_only()
@app_commands.default_permissions(manage_room=True)
async def automod_list(interaction: veiled.Interaction[ReferenceBot]) -> None:
    """List active AutoMod rules in this room."""
    room = interaction.room
    if room is None:
        return
    rules = await room.fetch_automod_rules()
    summary = "\n".join(f"- `{r.get('id')}`: {r.get('name')}" for r in rules) or "No AutoMod rules."
    await interaction.response.send_message(summary, ephemeral=True)


@tree.command(name="automod-block")
@app_commands.room_only()
@app_commands.default_permissions(manage_room=True)
@app_commands.describe(keyword="Keyword to block", name="Rule display name")
async def automod_block(
    interaction: veiled.Interaction[ReferenceBot],
    keyword: str,
    name: str = "Keyword Filter",
) -> None:
    """Create a keyword-blocking AutoMod rule."""
    room = interaction.room
    if room is None:
        return
    rule = await room.create_automod_rule(
        {
            "name": name,
            "event_type": 1,
            "trigger_type": 1,
            "trigger_metadata": {"keyword_filter": [keyword]},
            "actions": [{"type": 1, "metadata": {"custom_message": "That word is blocked."}}],
            "enabled": True,
        },
        reason=f"Created by {interaction.user}",
    )
    await interaction.response.send_message(
        f"Created AutoMod rule `{rule.get('id')}` blocking `{keyword}`.", ephemeral=True
    )


@tree.command()
@app_commands.room_only()
@app_commands.describe(voice_lane_id="Voice or stage lane ID", sound_id="Optional sound ID to play")
async def soundboard(
    interaction: veiled.Interaction[ReferenceBot],
    voice_lane_id: str | None = None,
    sound_id: str | None = None,
) -> None:
    """List room soundboard sounds or trigger one in a voice lane."""
    room = interaction.room
    if room is None:
        return
    if voice_lane_id and sound_id:
        await room.send_soundboard_sound(int(voice_lane_id), sound_id)
        await interaction.response.send_message(f"Played sound `{sound_id}`.", ephemeral=True)
        return
    sounds = await room.fetch_soundboard_sounds()
    lines = [f"- `{s.get('sound_id')}`: {s.get('name')}" for s in sounds]
    await interaction.response.send_message("\n".join(lines) or "No soundboard sounds.", ephemeral=True)


@tree.command(name="poll-voters")
@app_commands.room_only()
@app_commands.describe(message_id="Poll message ID", answer_id="1-based answer ID")
async def poll_voters(
    interaction: veiled.Interaction[ReferenceBot],
    message_id: str,
    answer_id: app_commands.Range[int, 1, 10],
) -> None:
    """List users who voted for a poll answer."""
    room = interaction.room
    lane = interaction.lane
    if room is None or not isinstance(lane, veiled.TextLane):
        return
    voters = await room.fetch_poll_answer_voters(lane.id, int(message_id), answer_id)
    names = ", ".join(str(u.get("username", u.get("id"))) for u in voters) or "No voters yet."
    await interaction.response.send_message(f"Answer {answer_id} voters: {names}", ephemeral=True)


@tree.command(name="poll-expire")
@app_commands.room_only()
@app_commands.default_permissions(manage_messages=True)
@app_commands.describe(message_id="Poll message ID")
async def poll_expire(interaction: veiled.Interaction[ReferenceBot], message_id: str) -> None:
    """End an active poll immediately."""
    room = interaction.room
    lane = interaction.lane
    if room is None or not isinstance(lane, veiled.TextLane):
        return
    await room.expire_poll(lane.id, int(message_id))
    await interaction.response.send_message(f"Expired poll `{message_id}`.", ephemeral=True)


@tree.command(name="audit-logs")
@app_commands.room_only()
@app_commands.default_permissions(manage_room=True)
@app_commands.describe(limit="Number of entries to fetch (1-50)")
async def audit_logs(
    interaction: veiled.Interaction[ReferenceBot],
    limit: app_commands.Range[int, 1, 50] = 10,
) -> None:
    """Display recent room audit log entries."""
    room = interaction.room
    if room is None:
        return
    data = await room.fetch_audit_logs(limit=limit)
    entries = data.get("audit_log_entries")
    count = len(entries) if isinstance(entries, list) else 0
    await interaction.response.send_message(f"Fetched {count} audit log entries.", ephemeral=True)


@tree.command()
@app_commands.room_only()
@app_commands.describe(query="Track URL or search query")
async def play(interaction: veiled.Interaction[ReferenceBot], query: str) -> None:
    """Queue a track with veilink (when installed and configured)."""
    if _veilink is None:
        await interaction.response.send_message(
            "Install `veilink` (`pip install veilink`) to enable voice playback.", ephemeral=True
        )
        return
    host = os.environ.get("VEILINK_HOST", "http://127.0.0.1:2333")
    password = os.environ.get("VEILINK_PASSWORD", "youshallnotpass")
    node = _veilink.Node(uri=host, password=password)
    await interaction.response.send_message(
        f"Prepared veilink playback request for `{query}` on `{node.uri}`.", ephemeral=True
    )


if __name__ == "__main__":
    bot.run(os.environ["VEILED_BOT_TOKEN"])
