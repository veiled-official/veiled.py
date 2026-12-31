# veiled.py

A Python library for Veiled bots. The API follows discord.py and uses Veiled names: `Room`, `Lane` and `Role`.

This is an alpha. It connects a bot, caches its rooms, sends and receives messages, and runs prefix commands and background loops. It has no slash commands or buttons yet. [PLAN.md](PLAN.md) lists what comes next.

The library needs Python 3.11 or later. It is not on PyPI yet. To install it from a checkout:

```sh
python -m pip install .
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

Commands need the `message_content` intent, also with a mention as the prefix.

`has_permissions` reads the permission overwrites of the lane. Veiled shows them only to a bot with the `manage_lanes` permission. `has_room_permissions` works without it. `is_owner` needs `owner_id` or `owner_ids`, because Veiled does not tell a bot who owns it.

## Development

```sh
uv sync
uv run ruff format --check
uv run ruff check
uv run mypy
uv run pytest
```
