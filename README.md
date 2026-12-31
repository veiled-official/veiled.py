# veiled.py

A Python library for Veiled bots. The API follows discord.py and uses Veiled names: `Room`, `Lane` and `Role`.

This is an alpha. It connects a bot, caches its rooms and dispatches events. It has no messages, commands or interactions yet. [PLAN.md](PLAN.md) lists what comes next.

The library needs Python 3.11 or later. It is not on PyPI yet. To install it from a checkout:

```sh
python -m pip install .
```

Do not install it next to the unrelated `veiled` package. Both packages use the import name `veiled`.

```python
import os

import veiled

client = veiled.Client(intents=veiled.Intents.default())


@client.event
async def on_ready():
    print(f"{client.user} is in {len(client.rooms)} rooms")


@client.event
async def on_lane_create(lane):
    print(f"{lane.name} is new in {lane.room.name}")


client.run(os.environ["VEILED_BOT_TOKEN"])
```

`on_socket_event(name, payload)` receives every gateway event, also those without their own handler name. A handler for an event that this version does not dispatch raises `UnsupportedFeature`.

Veiled keeps missed events and sends them again after a reconnect. The library acknowledges such an event after its handlers finish, also when a handler raises. A handler that never finishes stops the replay of later events. A bot can receive the same event again after a restart.

## Development

```sh
uv sync
uv run ruff format --check
uv run ruff check
uv run mypy
uv run pytest
```
