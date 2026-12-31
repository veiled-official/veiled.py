# veiled.py plan

veiled.py is the Python counterpart of `@veiled-org/js`. The API follows discord.py. The names follow Veiled. The server code in the `veiled` repository decides every wire detail. We looked at it and at veiled.js 2.0.0 in December 2026.

## Names and defaults

- Distribution `veiled.py`, import `veiled`, Python 3.11 or later, MIT licence.
- Runtime dependencies: `aiohttp` and `python-socketio`.
- One package. `veiled.ext.commands` and `veiled.ext.tasks` arrive in milestone 3.
- There are no `Guild` or `Channel` aliases.
- `veiled.py`, `veiled-py` and `veiledpy` were free on PyPI when we checked.
- **Import conflict:** PyPI has an unrelated `veiled` package (0.2.6, a Fernet encryption tool). It also installs `veiled/__init__.py`. If both packages are installed, one overwrites files of the other.

## Architecture

| Module | Task |
| --- | --- |
| `client.py` | Public `Client`: login, run, close, events |
| `session.py` | Connects the gateway, the cache and the event handlers |
| `dispatcher.py`, `events.py` | Runs handlers, resolves `wait_for`, refuses events that never arrive |
| `http/` | Requests, rate limits, error classes |
| `gateway/transport.py` | The only module that uses Socket.IO |
| `gateway/connection.py`, `gateway/replay.py` | Reconnects, duplicate events, acknowledgements |
| `state/` | Room cache, room loading, changes between two loads |

Main decisions:

- **IDs are `int`.** Veiled sends numeric Snowflake strings with the epoch 1420070400000, the same as Discord. `created_at` comes from the ID. This comes from the server code. A live test confirmed it: the time in the room and lane IDs equals their `createdAt`.
- **Only a 429 answer is repeated.** The library waits for `Retry-After`, at most five times. A timeout, a lost connection or a 5xx answer raises, because Veiled may have processed the request. A wait above `max_ratelimit_timeout` (60 seconds) raises `RateLimited`.
- **Requests other than GET run one at a time per route.** This keeps messages in order. Interaction answers are exempt, because they are due in 3 seconds.
- **Events wait until the rooms are loaded.** After a reconnect the client loads the rooms again, dispatches `on_resumed`, then dispatches the differences.
- **The client acknowledges a replayed event after its handlers finish,** also when a handler raises. A handler that never finishes stops the replay of later events. `close()` does not wait for handlers and does not acknowledge their events.
- **Delivery is at least once.** The client remembers 10,000 event IDs in memory. A bot can receive an event again after a restart.
- **The token stays out of logs.** The Socket.IO library writes it to its logs, so veiled.py turns these logs off. `HTTPException` has no `response` attribute, because that object holds the token.

## Differences from discord.py

- One gateway connection per `Client`. There is no `AutoShardedClient`. The user passes `shard_id` and `shard_count`.
- `max_ratelimit_timeout` is 60 seconds by default, not unlimited.
- The gateway has no session resume. Veiled replays stored events for 30 days instead.
- `on_socket_event(name, payload)` is an addition. It receives every gateway event.
- An event handler that this version cannot call raises `UnsupportedFeature`. An unknown `Client` option raises `TypeError`.
- `Intents.default()` includes the direct message intents and excludes `members`, `message_content` and `presences`.
- `Room.default_role` and `Client.user` can be `None`.
- `Object` compares equal only within one class.

## Name table

| discord.py | veiled.py | Milestone |
| --- | --- | --- |
| `Client`, `Intents`, `Permissions`, `Object` | same | 1 |
| `Client.guilds`, `get_guild()` | `Client.rooms`, `get_room()` | 1 |
| `Client.get_channel()`, `get_all_channels()` | `get_lane()`, `get_all_lanes()` | 1 |
| `Guild` | `Room` | 1 |
| `Guild.channels`, `text_channels` | `Room.lanes`, `text_lanes` | 1 |
| `TextChannel`, `VoiceChannel`, `StageChannel` | `TextLane`, `VoiceLane`, `StageLane` | 1 |
| `ForumChannel`, `CategoryChannel` | `ForumLane`, `CategoryLane` | 1 |
| none | `LinkLane` | 1 |
| `ChannelType` | `LaneType` | 1 |
| `Role`, `User`, `ClientUser`, `AppInfo` | same | 1 |
| `Intents.guilds` | `Intents.rooms` | 1 |
| `Permissions.view_channel`, `manage_channels` | `view_lanes`, `manage_lanes` | 1 |
| `Permissions.manage_guild` | `manage_room` | 1 |
| `DiscordException`, `DiscordServerError` | `VeiledException`, `VeiledServerError` | 1 |
| `utils.DISCORD_EPOCH` | `utils.VEILED_EPOCH` | 1 |
| `on_guild_join`, `on_guild_remove`, `on_guild_update` | `on_room_join`, `on_room_remove`, `on_room_update` | 1 |
| `on_guild_channel_create`, `_update`, `_delete` | `on_lane_create`, `_update`, `_delete` | 1 |
| `on_guild_role_create`, `_update`, `_delete` | `on_role_create`, `_update`, `_delete` | 1 |
| `Message.channel`, `Message.guild` | `Message.lane`, `Message.room` | 2 |
| `Embed`, `File`, `AllowedMentions` | same | 2 |
| `commands.Bot`, `Context`, `Cog`, `tasks.loop` | same | 3 |
| `ctx.guild`, `ctx.channel` | `ctx.room`, `ctx.lane` | 3 |
| `commands.guild_only()` | `commands.room_only()` | 3 |
| `app_commands`, `CommandTree`, `ui` | same | 4 |
| `Interaction.guild`, `Interaction.channel` | `Interaction.room`, `Interaction.lane` | 4 |
| `Member`, `Thread`, `Invite`, `Webhook`, `ScheduledEvent` | same | 5 |
| `PermissionOverwrite`, `DMChannel` | `PermissionOverwrite`, `DMLane` | 5 |

Names for milestones 2 to 5 are proposals.

## Milestones and coverage

1. **Foundation: built.** Packaging, CI file, REST, gateway, replay, `Client`, intents, permissions, errors, cache of rooms, lanes and roles.
2. **Messages.** Messages, replies, edits, reactions, files, embeds, allowed mentions, avatars and icons.
3. **Commands.** `ext.commands` and `ext.tasks`.
4. **Interactions.** Slash commands, `tree.sync()`, buttons, selects, modals. The first answer is due in 3 seconds. The token lasts 15 minutes.
5. **Room management.** Members, roles, moderation, overwrites, threads, forums, invites, webhooks, scheduled events, direct messages, presence.
6. **Release.** Documentation, migration guide, examples, a long connection test, PyPI.

Voice playback is outside the plan. Music bots can use `veilink`.

## Server gaps

We found these in the server code. We did not change it.

1. `GET /rooms/:id/lanes` answers 400 for every failure, including "Access denied" and internal errors. The library reads the text to see that a bot lost access.
2. The gateway answers `Invalid bot token` also when its database lookup fails. The library checks the token again with `GET /bots/@me`.
3. `BOT_ROOM_ADD` and `BOT_ROOM_REMOVE` go to every shard. `GET /bots/@me/rooms` returns the rooms of all shards. The library filters both.
4. `BOT_ROOM_ADD` and `BOT_ROOM_REMOVE` are not replayed. The library finds these changes when it loads the rooms again.
5. `DM_MESSAGE_UPDATE` and `DM_MESSAGE_DELETE` are not in the event-to-intent map. Bots probably never receive them. Check this before milestone 5.
6. No bot route returns one message or one member by ID. This affects `fetch_message` and `fetch_member`.
7. The message limit is 5 messages in 5 seconds per bot, not per lane. A bot in many rooms reaches it quickly.
8. The Socket.IO gateway route gives no recommended shard count.
9. Interactions, voice, presence and direct message events are not replayed.

Two observations about veiled.js: it does not filter its room cache by shard, and its plan still describes cuid IDs and a 3 minute answer time.

## Open questions

1. Can the server return one message and one member by ID before milestones 2 and 5?

## Decisions

- Leo keeps the names: install `veiled.py`, import `veiled`. The README warns about the unrelated `veiled` package.

## Live test

On 31 December 2026 a test bot logged in to production, loaded one room with one text lane and two roles, and stayed connected for 20 seconds. Veiled replayed one missed `MESSAGE_DELETE` event and accepted the acknowledgement. Reconnects, rate limits, other lane types and room changes were tested only against the fake server.
