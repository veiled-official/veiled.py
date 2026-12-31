# veiled.py

A Python library for Veiled bots. The API follows discord.py and uses Veiled names: `Room`, `Lane` and `Role`.

[Guide](https://veiled-official.github.io/veiled.py/) · [API reference](https://veiled-official.github.io/veiled.py/api-reference/index.html) · [Coming from discord.py](https://veiled-official.github.io/veiled.py/migrating-from-discord-py/) · [Examples](https://github.com/veiled-official/veiled.py/tree/main/examples) · [Developer portal](https://dev.veiled.lol/) · [Veiled docs](https://docs.veiled.lol/)

This is an alpha. It connects a bot, caches its rooms, sends and receives messages, runs text commands, slash commands, buttons, forms and background loops, and manages members, roles, lanes, threads and invites.

The library needs Python 3.11 or later. To install it from PyPI:

```sh
python -m pip install --pre veiled.py
```

Do not install it next to the unrelated `veiled` package. Both packages use the import name `veiled`.

```python
import os

import veiled

intents = veiled.Intents.default()
intents.message_content = True
client = veiled.Client(intents=intents)


@client.event
async def on_ready():
    print(f"{client.user} is in {len(client.rooms)} rooms")


@client.event
async def on_message(message):
    if message.author == client.user:
        return
    if message.content == "!ping":
        embed = veiled.Embed(title="Pong!", color=veiled.Color.green())
        await message.reply(embed=embed, mention_author=False)


client.run(os.environ["VEILED_BOT_TOKEN"])
```

Veiled must approve the `message_content` intent for your application. Without it, `message.content` is always empty, also when a message mentions the bot.

`on_socket_event(name, payload)` receives every gateway event, also those without their own handler name. A handler for an event that this version does not dispatch raises `UnsupportedFeature`.

Veiled keeps some missed events and sends them again after a reconnect. Normal new messages are not among them. The library acknowledges such an event after its handlers finish, also when a handler raises. A handler that never finishes stops the replay of later events. A bot can receive the same event again after a restart.

## Commands and loops

```python
import os

import veiled
from veiled.ext import commands, tasks

intents = veiled.Intents.default()
intents.message_content = True


class Counter(commands.Cog):
    def __init__(self):
        self.minutes = 0

    async def cog_load(self):
        self.tick.start()

    async def cog_unload(self):
        self.tick.cancel()

    @tasks.loop(minutes=1)
    async def tick(self):
        self.minutes += 1

    @commands.command()
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def uptime(self, ctx):
        """Show how long the bot runs."""
        await ctx.send(f"{self.minutes} minutes")


class MyBot(commands.Bot):
    async def setup_hook(self):
        await self.add_cog(Counter())


bot = MyBot(commands.when_mentioned_or("!"), intents=intents)


@bot.command()
async def add(ctx, a: int, b: int):
    """Add two numbers."""
    await ctx.send(a + b)


bot.run(os.environ["VEILED_BOT_TOKEN"])
```

Text commands need the `message_content` intent, also with a mention as the prefix.

`has_permissions` reads the permission overwrites of the lane. Veiled shows them only to a bot with the `manage_lanes` permission. `has_room_permissions` works without it. `is_owner` needs `owner_id` or `owner_ids`, because Veiled does not tell a bot who owns it.

## Slash commands and buttons

```python
import os

import veiled
from veiled import app_commands, ui


class MyClient(veiled.Client):
    def __init__(self):
        super().__init__(intents=veiled.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        await self.tree.sync()


client = MyClient()


class Feedback(ui.Modal, title="Feedback"):
    text = ui.TextInput(label="Your opinion", style=veiled.TextStyle.paragraph)

    async def on_submit(self, interaction):
        await interaction.response.send_message(f"Thanks: {self.text.value}", ephemeral=True)


class Panel(ui.View):
    @ui.button(label="Give feedback", style=veiled.ButtonStyle.green)
    async def feedback(self, interaction, button):
        await interaction.response.send_modal(Feedback())


@client.tree.command()
@app_commands.describe(user="Who to greet")
async def greet(interaction: veiled.Interaction, user: veiled.User):
    """Greet someone."""
    await interaction.response.send_message(f"Hello {user.mention}", view=Panel())


client.run(os.environ["VEILED_BOT_TOKEN"])
```

`tree.sync()` replaces every registered command of the bot in that scope. To test in one room, use `tree.copy_global_to(room=...)` and `tree.sync(room=...)`.

Answer within 3 seconds, or call `interaction.response.defer()` first. A deferral fixes whether the next message is private. Use `interaction.followup.send()` for more messages. Veiled cannot limit the mentions in an answer, so do not repeat user text in a public answer without a check.

`commands.Bot` has a tree in `bot.tree`. `@bot.hybrid_command()` creates a text command and a slash command together.

## Room management

```python
import datetime
import os

import veiled
from veiled.ext import commands

intents = veiled.Intents.default()
intents.members = True
intents.message_content = True
bot = commands.Bot("!", intents=intents)


@bot.event
async def on_member_join(member):
    await member.send(f"Welcome to {member.room.name}!")


@bot.command()
@commands.room_only()
@commands.has_room_permissions(moderate_members=True)
async def mute(ctx, member: veiled.Member, minutes: int):
    """Stop a member from writing."""
    await member.timeout(datetime.timedelta(minutes=minutes), reason=f"By {ctx.author}")


@bot.command()
@commands.room_only()
@commands.has_room_permissions(manage_lanes=True)
async def private(ctx, name: str, role: veiled.Role):
    """Create a lane for one role."""
    overwrites = {
        ctx.room.default_role: veiled.PermissionOverwrite(view_lanes=False),
        role: veiled.PermissionOverwrite(view_lanes=True),
    }
    lane = await ctx.room.create_text_lane(name, overwrites=overwrites)
    await ctx.send(lane.mention)


bot.run(os.environ["VEILED_BOT_TOKEN"])
```

`room.members` and the member events need the `members` intent. Veiled must approve it for your application. Without it, `message.author` is a `User`, and `room.fetch_member()` still works. With it, the client loads every member of every room at the start.

`webhook.url` is a secret. Everyone who has it can send messages. Veiled shows it only for a new webhook and after `webhook.reset_url()`.

## Examples

- `examples/moderation.py` has slash commands that time out, kick and ban members.
- `examples/tickets.py` has a ticket button, a form and private threads. It keeps working after a restart.

## Development

```sh
uv sync
uv run ruff format --check
uv run ruff check
uv run mypy
uv run pytest
uv run --group docs sphinx-build -W docs docs/_build
```

The last command writes the guide and the API reference to `docs/_build/index.html`.
