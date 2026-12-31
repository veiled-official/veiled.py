# veiled.py plan

veiled.py is the Python counterpart of `@veiled-org/js`. The API follows discord.py. The names follow Veiled. The server code in the `veiled` repository decides every wire detail. We looked at it and at veiled.js 2.0.0 in December 2026.

## Names and defaults

- Distribution `veiled.py`, import `veiled`, Python 3.11 or later, MIT licence.
- Runtime dependencies: `aiohttp` and `python-socketio`.
- One package with `veiled.ext.commands` and `veiled.ext.tasks`.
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
| `state/` | Room cache, message cache, users, and the handling of each gateway event |
| `messageable.py`, `history.py`, `outgoing.py` | Sending, reading and deleting messages in a lane |
| `message.py`, `reaction.py`, `embed.py`, `file.py` and others | One public class or concern per file |
| `ext/commands/bot.py`, `cog.py`, `extensions.py` | `Bot`, cogs, and modules that load at run time |
| `ext/commands/core.py`, `groups.py`, `context.py` | Commands, groups and the context of one use |
| `ext/commands/view.py`, `arguments.py`, `converter.py`, `model_converters.py`, `flags.py` | From the text of a message to the arguments of a function |
| `ext/commands/checks.py`, `access.py`, `cooldowns.py` | Checks, roles and permissions, cooldowns |
| `ext/commands/help.py`, `help_pages.py`, `paginator.py` | Help commands |
| `ext/tasks/` | `tasks.loop` |

Main decisions:

- **IDs are `int`.** Veiled sends numeric Snowflake strings with the epoch 1420070400000, the same as Discord. `created_at` comes from the ID. This comes from the server code. A live test confirmed it: the time in the room and lane IDs equals their `createdAt`.
- **Only a 429 answer is repeated.** The library waits for `Retry-After`, at most five times. A timeout, a lost connection or a 5xx answer raises, because Veiled may have processed the request. A wait above `max_ratelimit_timeout` (60 seconds) raises `RateLimited`.
- **Requests other than GET run one at a time per route.** This keeps messages in order. Interaction answers are exempt, because they are due in 3 seconds.
- **Events wait until the rooms are loaded.** After a reconnect the client loads the rooms again, dispatches `on_resumed`, then dispatches the differences.
- **The client acknowledges a replayed event after its handlers finish,** also when a handler raises. A handler that never finishes stops the replay of later events. `close()` does not wait for handlers and does not acknowledge their events.
- **Delivery is at least once.** The client remembers 10,000 event IDs in memory. A bot can receive an event again after a restart.
- **Message events of one lane run in order.** The client drops the second copy of an edit or a deletion.
- **Files upload one by one before the message.** Veiled refuses parallel uploads of one bot. If Veiled publishes the message without some files, `send()` raises `IncompleteUpload` with the published message.
- **Users load when they are missing.** Reactions and mentions carry only an ID, so the client asks `GET /users/:id` once and remembers 10,000 users.
- **The token stays out of logs.** The Socket.IO library writes it to its logs, so veiled.py turns these logs off. `HTTPException` has no `response` attribute, because that object holds the token.

## Differences from discord.py

- One gateway connection per `Client`. There is no `AutoShardedClient`. The user passes `shard_id` and `shard_count`.
- `max_ratelimit_timeout` is 60 seconds by default, not unlimited.
- The gateway has no session resume. Veiled replays stored events for 30 days instead.
- `on_socket_event(name, payload)` is an addition. It receives every gateway event.
- An event handler that this version cannot call raises `UnsupportedFeature`. An unknown `Client` option raises `TypeError`.
- `Intents.default()` includes the direct message intents and excludes `members`, `message_content` and `presences`.
- `Room.default_role` and `Client.user` can be `None`.
- `Object` compares equal only within one class. Users compare by ID, so `message.author == client.user` works.
- `message.content` is empty without the `message_content` intent. Discord makes an exception for mentions and own messages. Veiled does not.
- `history()` leaves out messages in threads. It takes messages as limits, not dates. `oldest_first=True` needs `after`.
- A message in a thread has a `PartialMessageable` as its lane until milestone 5. It can send and fetch. It cannot show typing or read history.
- `message.author` is a `User`, not a `Member`, until milestone 5.
- `edit()` has no `allowed_mentions`, because the Veiled route ignores it. The default of the client also does not apply to an edit.
- `send()` has no `tts`, `stickers`, `poll`, `nonce`, `view`, `silent` and `suppress_embeds`. Python raises `TypeError` for them. `view` arrives in milestone 4.
- Veiled stores a mention as an HTML `<span>`. `message.content` gives `<@id>`, `<@&id>`, `@everyone` and `@here` again.
- `commands.Bot` starts no command for messages of bots, webhooks and Veiled. Every prefix needs the `message_content` intent. The bot logs a warning without it.
- `has_permissions` and `bot_has_permissions` load the lane overwrites. Without `manage_lanes` they raise `ClientException`, and the command does not run. Discord sends this data to every bot. `has_room_permissions` ignores overwrites.
- Role and permission checks send requests, at most once for each address and message. There is no `ctx.permissions`.
- `Bot.is_owner()` needs `owner_id` or `owner_ids`. Without them it raises `UnsupportedFeature`.
- An unknown command option raises `TypeError`. discord.py ignores it.
- `UserConverter` finds a name only among users that the bot has seen. There is no `MemberConverter` until milestone 5.
- `MessageConverter` takes `<message ID>` or `<lane ID>-<message ID>`, not a link.
- `clean_content` has only the option `fix_lane_mentions`. `BucketType.role`, `CogMeta`, `AutoShardedBot`, `dm_only` and the help option `dm_help=True` do not exist.
- `hybrid_command`, `GroupCog` and `Bot.tree` arrive in milestone 4.
- `tasks.loop` runs an iteration again after a network error, as discord.py does. A message can be sent twice. `reconnect=False` prevents that.
- `Attachment.url` stops working after about an hour.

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
| `Message.channel_mentions` | `Message.lane_mentions` | 2 |
| `Embed`, `File`, `AllowedMentions`, `Color` | same | 2 |
| `Attachment`, `Asset`, `Reaction`, `PartialEmoji`, `PartialMessage` | same | 2 |
| `RawMessageDeleteEvent.channel_id`, `guild_id` | `lane_id`, `room_id` | 2 |
| message and reaction events, with and without `raw_` | same | 2 |
| `commands.Bot`, `Context`, `Cog`, `tasks.loop` | same | 3 |
| `ctx.guild`, `ctx.channel` | `ctx.room`, `ctx.lane` | 3 |
| `commands.guild_only()` | `commands.room_only()` | 3 |
| `has_guild_permissions`, `bot_has_guild_permissions` | `has_room_permissions`, `bot_has_room_permissions` | 3 |
| `BucketType.guild`, `BucketType.channel` | `BucketType.room`, `BucketType.lane` | 3 |
| `TextChannelConverter`, `GuildConverter` and others | `TextLaneConverter`, `RoomConverter` and others | 3 |
| `ChannelNotFound`, `GuildNotFound`, `NSFWChannelRequired` | `LaneNotFound`, `RoomNotFound`, `NSFWLaneRequired` | 3 |
| `CurrentChannel`, `CurrentGuild` | `CurrentLane`, `CurrentRoom` | 3 |
| `app_commands`, `CommandTree`, `ui` | same | 4 |
| `Interaction.guild`, `Interaction.channel` | `Interaction.room`, `Interaction.lane` | 4 |
| `Member`, `Thread`, `Invite`, `Webhook`, `ScheduledEvent` | same | 5 |
| `PermissionOverwrite`, `DMChannel` | `PermissionOverwrite`, `DMLane` | 5 |

Names for milestones 4 and 5 are proposals.

## Milestones and coverage

1. **Foundation: built.** Packaging, CI file, REST, gateway, replay, `Client`, intents, permissions, errors, cache of rooms, lanes and roles.
2. **Messages: built.** Messages, replies, edits, reactions, pins, history, files, embeds, allowed mentions, avatars and icons.
3. **Commands: built.** `ext.commands` with groups, cogs, extensions, converters, flags, checks, cooldowns and help. `ext.tasks`.
4. **Interactions.** Slash commands, `tree.sync()`, buttons, selects, modals. The first answer is due in 3 seconds. The token lasts 15 minutes.
5. **Room management.** Members, roles, moderation, overwrites, threads, forums, invites, webhooks, scheduled events, direct messages, presence.
6. **Release.** Documentation, migration guide, examples, a long connection test, PyPI.

Voice playback is outside the plan. Music bots can use `veilink`.

## Server gaps

We found these in the server code. Only gap 17 has a fix.

1. `GET /rooms/:id/lanes` answers 400 for every failure, including "Access denied" and internal errors. The library reads the text to see that a bot lost access.
2. The gateway answers `Invalid bot token` also when its database lookup fails. The library checks the token again with `GET /bots/@me`.
3. `BOT_ROOM_ADD` and `BOT_ROOM_REMOVE` go to every shard. `GET /bots/@me/rooms` returns the rooms of all shards. The library filters both.
4. `BOT_ROOM_ADD` and `BOT_ROOM_REMOVE` are not replayed. The library finds these changes when it loads the rooms again.
5. `DM_MESSAGE_UPDATE` and `DM_MESSAGE_DELETE` are not in the event-to-intent map. Bots probably never receive them. Check this before milestone 5.
6. No bot route returns one member by ID. This affects `fetch_member`. For one message, the library uses `GET /lanes/:id/messages?around=<id>&limit=1`.
7. The message limit is 5 messages in 5 seconds per bot, not per lane. A bot in many rooms reaches it quickly.
8. The Socket.IO gateway route gives no recommended shard count.
9. Interactions, voice, presence and direct message events are not replayed.
10. **New messages are not replayed.** `createLaneMessage` sends `MESSAGE_CREATE` without an outbox row. A bot that is offline for a moment never receives those messages. Edits and deletions are replayed.
11. **Quoted text reaches bots without the `message_content` intent.** `redactBotMessageContent` removes `content`, `embeds`, `attachments`, `components` and `poll` from the message. It leaves `replyTo.content` and `forwardedFrom` in place. The library does not show them.
12. `MESSAGE_DELETE` arrives twice, and an edit with a link preview does too. One copy has no event ID.
13. `GET /messages/:id/reactions/:emoji` and `GET /lanes/:id/pins` leave out `isBot` of the users.
14. `PATCH /messages/:id` ignores `allowed_mentions`.
15. Pinning a message sends no `MESSAGE_UPDATE`. Bots see only the pin notice.
16. History cannot start at a date. A cursor to a message that a single request deleted gives 404.
17. Bots receive mentions in `content` as HTML spans with the display name. **Fixed on 31 December 2026:** veiled.js converts them since commit `e247d93`. The server escapes the names on the branch `fix/escape-mention-names` (commit `449a99103`). That branch is not merged.
18. `GET /bots/@me` does not name the owner of the application. This affects `is_owner`.
19. `GET /lanes/:id/permission-overwrites` needs `MANAGE_CHANNELS`, and no other route outside `/api/v10` gives the lane permissions of a member. This affects `has_permissions`.
20. A nickname that contains `@here` or another mentioned name can get a second span inside its own. This comes from reading `formatMentionsInContent`. We did not test it.

Observations about veiled.js:

- It does not filter its room cache by shard.
- Its plan still describes cuid IDs and a 3 minute answer time.
- It puts the file before the description in the upload form. The upload route reads the description before it reads the file, so descriptions are probably lost. We did not run veiled.js. With the description first, a live upload kept it.

## Open questions

1. Can the server return one member by ID before milestone 5?
2. Can the server replay new messages (gap 10)?
3. Can `GET /bots/@me` return the owner ID (gap 18)?
4. Can a bot read lane permissions without `manage_lanes` (gap 19)?

## Decisions

- Leo keeps the names: install `veiled.py`, import `veiled`. The README warns about the unrelated `veiled` package.

## Live test

On 31 December 2026 a test bot logged in to production, loaded one room with one text lane and two roles, and stayed connected for 20 seconds. Veiled replayed one missed `MESSAGE_DELETE` event and accepted the acknowledgement. Reconnects, rate limits, other lane types and room changes were tested only against the fake server.
