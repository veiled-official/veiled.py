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
| `interactions/` | `Interaction`, the first answer, follow-ups, private messages. `exchange.py` holds the rules for the order of answers |
| `app_commands/` | Slash commands, groups, context menus, options, checks and `CommandTree` |
| `ui/` | Buttons, menus, layouts, modals and dynamic items |
| `access.py`, `cooldown.py`, `callables.py` | What text commands and slash commands share |
| `gateway/transport.py` | The only module that uses Socket.IO |
| `gateway/connection.py`, `gateway/replay.py` | Reconnects, duplicate events, acknowledgements |
| `state/` | Room cache, message cache, users, and the handling of each gateway event |
| `messageable.py`, `history.py`, `outgoing.py` | Sending, reading and deleting messages in a lane |
| `room_parts/` | The parts of `Room`: members, moderation, roles, lanes, invites, threads, scheduled events |
| `member.py`, `thread.py`, `forum.py`, `dm.py`, `invite.py`, `webhook.py`, `scheduled_event.py`, `presence.py` | The models of room management |
| `lane_options.py`, `role_options.py`, `overwrites.py` | From Python options to the fields of the API |
| `message.py`, `reaction.py`, `embed.py`, `file.py` and others | One public class or concern per file |
| `ext/commands/bot.py`, `cog.py`, `extensions.py` | `Bot`, cogs, and modules that load at run time |
| `ext/commands/core.py`, `groups.py`, `context.py` | Commands, groups and the context of one use |
| `ext/commands/hybrid.py`, `group_cog.py`, `deferral.py` | Commands for messages and slash commands together |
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
- **One state machine answers an interaction.** Veiled takes one callback. A deferral uses it in part, and the next answer completes it. `exchange.py` hides this, so that `defer()` and `followup.send()` work as in discord.py.
- **A private message is an `EphemeralMessage`.** Veiled does not store it as a message. It has a text as its ID, and it cannot be pinned, answered or reacted to.
- **Interactions run apart from the gateway events.** A slow command does not delay other events.
- **Members are in the cache only with the `members` intent.** With it, the client loads all members of each room at the start and after a reconnect, 500 for each request. Without it, `room.members` is empty.
- **A thread loads once.** The first message in an unknown thread causes one `GET /threads/:id`. If the request fails, `message.lane` is a `PartialMessageable` and the client logs a warning.
- **Each lane type has its own options.** An option that Veiled ignores for that type raises `TypeError`.
- **The address of a webhook is a secret.** It is not in `repr()` or in logs.
- **The interaction token is not public.** It works only for `/api/v10`, which the library does not use.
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
- A message in a thread has a `Thread` as its lane. A thread cannot show typing or list pins. Its history is oldest first only.
- `message.author` is a `Member` only with the `members` intent. Without it, it is a `User`, because Veiled does not send the member with a message.
- `lane.edit()`, `create_text_lane()` and similar methods take their options by name. An unknown option raises `TypeError`.
- A new thread needs a message. Use `message.create_thread()`, or `create_thread(content=...)` on a lane.
- `unban()`, `Lane.delete()` and the end of a timeout take no `reason`, because Veiled does not store one.
- `Webhook.send()` needs a logged-in bot. There is no `Webhook.from_url()`, and webhook messages cannot be edited through the webhook.
- A scheduled event can be cancelled, not deleted. `cancel()` causes `on_scheduled_event_update`.
- Direct messages and webhooks have no `allowed_mentions`.
- Not available: `Room.edit()`, `Lane.move()`, `Lane.permissions_for()`, `fetch_ban()`, bulk bans, edits of invites, role icons from files, gradient colors, event covers, recurring events, tags of an existing post, presence options at the start, emoji and sticker management, the audit log, polls and AutoMod.
- `edit()` has no `allowed_mentions`, because the Veiled route ignores it. The default of the client also does not apply to an edit.
- `send()` has no `tts`, `stickers`, `poll`, `nonce`, `silent` and `suppress_embeds`. Python raises `TypeError` for them.
- Veiled stores a mention as an HTML `<span>`. `message.content` gives `<@id>`, `<@&id>`, `@everyone` and `@here` again.
- `commands.Bot` starts no command for messages of bots, webhooks and Veiled. Every prefix needs the `message_content` intent. The bot logs a warning without it.
- `has_permissions` and `bot_has_permissions` load the lane overwrites. Without `manage_lanes` they raise `ClientException`, and the command does not run. Discord sends this data to every bot. `has_room_permissions` ignores overwrites.
- Role and permission checks send requests, at most once for each address and message. There is no `ctx.permissions`.
- `Bot.is_owner()` needs `owner_id` or `owner_ids`. Without them it raises `UnsupportedFeature`.
- An unknown command option raises `TypeError`. discord.py ignores it.
- `UserConverter` finds a name only among users that the bot has seen. `MemberConverter` asks Veiled, so it works without the `members` intent.
- `MessageConverter` takes `<message ID>` or `<lane ID>-<message ID>`, not a link.
- `clean_content` has only the option `fix_lane_mentions`. `BucketType.role`, `CogMeta`, `AutoShardedBot` and the help option `dm_help=True` do not exist.
- `Interaction.id` is a `str`. Commands have a numeric ID, components have a UUID. `Interaction` has no `token`, `locale` and `permissions`.
- `Interaction.user` is a `Member` in a room, also without the `members` intent. `Interaction.lane` is the lane, also for a command in a thread, because Veiled does not name the thread.
- In direct messages, buttons, menus and forms work, but Veiled has no slash commands there. A follow-up must be private. A public one raises `UnsupportedFeature`.
- An answer to an interaction has no `allowed_mentions`. The default of the client does not apply either, and the client logs a warning once.
- A deferral fixes the visibility of the next message. `followup.send(ephemeral=True)` after a public `defer()` raises `ClientException`. Discord ignores the option there.
- `delete_original_response()` cannot remove a deferral that has no message yet. It raises `ClientException`.
- `followup.send()` has no `wait`. It always returns the message.
- `Message.components` holds the data of the API. `ui.View.from_message()` gives objects.
- `app_commands.checks.has_permissions` loads the lane overwrites, as in `ext.commands`. `default_permissions` needs no request.
- `app_commands` has no translation, `Timestamp`, `allowed_contexts` and `allowed_installs`. `nsfw=True` raises `UnsupportedFeature`. Option descriptions come from `@describe`, not from the docstring.
- `ui` has no `FileUpload`, `RadioGroup` and `Checkbox`, no premium buttons, and no numeric `id` for items.
- `AppCommand` can be deleted but not edited, because Veiled replaces the whole list. It has no `mention`.
- A hybrid command takes no `FlagConverter`, `Greedy` or `*args`, unless `with_app_command=False`.
- `ctx.send()` in a slash command refuses `allowed_mentions`, `reference` and `mention_author`.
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
| `app_commands`, `CommandTree`, `ui`, `hybrid_command`, `GroupCog` | same | 4 |
| `app_commands.guild_only()`, `guilds()` | `room_only()`, `rooms()` | 4 |
| `tree.sync(guild=)`, `copy_global_to(guild=)` | `sync(room=)`, `copy_global_to(room=)` | 4 |
| `ui.ChannelSelect(channel_types=)` | `ui.LaneSelect(lane_types=)` | 4 |
| `InteractionResponseType.channel_message` | `InteractionResponseType.lane_message` | 4 |
| `AppCommandOptionType.channel` | `AppCommandOptionType.lane` | 4 |
| `Interaction.guild`, `Interaction.channel` | `Interaction.room`, `Interaction.lane` | 4 |
| `Member`, `Thread`, `Invite`, `Webhook`, `ScheduledEvent` | same | 5 |
| `PermissionOverwrite`, `DMChannel` | `PermissionOverwrite`, `DMLane` | 5 |
| `User.dm_channel`, `create_dm()` | `User.dm_lane`, `create_dm()` | 5 |
| `Guild.create_text_channel()` and others | `Room.create_text_lane()` and others | 5 |
| `Member.guild_permissions` | `Member.room_permissions` | 5 |
| `on_member_join`, `on_thread_create`, `on_invite_create` and others | same | 5 |

## Milestones and coverage

1. **Foundation: built.** Packaging, CI file, REST, gateway, replay, `Client`, intents, permissions, errors, cache of rooms, lanes and roles.
2. **Messages: built.** Messages, replies, edits, reactions, pins, history, files, embeds, allowed mentions, avatars and icons.
3. **Commands: built.** `ext.commands` with groups, cogs, extensions, converters, flags, checks, cooldowns and help. `ext.tasks`.
4. **Interactions: built and tested live.** Slash commands, groups, context menus, autocomplete, `tree.sync()`, buttons, selects, layouts, modals, dynamic items, persistent views, hybrid commands and `GroupCog`. The first answer is due in 3 seconds. The bot can answer for 15 minutes.
5. **Room management: built and tested live, except the member cache and member events.** Members, roles, moderation, overwrites, threads, forums, invites, webhooks, scheduled events, direct messages, presence.
6. **Release: version `0.1.0a0`.** A guide site in `guide/`, the same design as the guide of veiled.js. Sphinx builds the API reference. `guide.yml` checks the code of the guide and publishes both to GitHub Pages. Two examples. `release.yml` publishes to PyPI when a GitHub release appears.

Voice playback is outside the plan. Music bots can use `veilink`.

## Server gaps

We found these in the server code. Gaps 11, 17 and 30 are fixed in production. A push to `main` of the server only builds images. The deploy is a separate manual run.

1. `GET /rooms/:id/lanes` answers 400 for every failure, including "Access denied" and internal errors. The library reads the text to see that a bot lost access.
2. The gateway answers `Invalid bot token` also when its database lookup fails. The library checks the token again with `GET /bots/@me`.
3. `BOT_ROOM_ADD` and `BOT_ROOM_REMOVE` go to every shard. `GET /bots/@me/rooms` returns the rooms of all shards. The library filters both.
4. `BOT_ROOM_ADD` and `BOT_ROOM_REMOVE` are not replayed. The library finds these changes when it loads the rooms again.
5. `DM_MESSAGE_UPDATE` and `DM_MESSAGE_DELETE` are not in the event-to-intent map. The server code confirms that bots never receive them.
6. No bot route returns one member by ID. `fetch_member` uses `GET /rooms/:id/members?search=<id>`. For one message, the library uses `GET /lanes/:id/messages?around=<id>&limit=1`.
7. The message limit is 5 messages in 5 seconds per bot, not per lane. A bot in many rooms reaches it quickly.
8. The Socket.IO gateway route gives no recommended shard count.
9. Interactions, voice, presence and direct message events are not replayed.
10. **New messages are not replayed.** `createLaneMessage` sends `MESSAGE_CREATE` without an outbox row. A bot that is offline for a moment never receives those messages. Edits and deletions are replayed.
11. **Quoted text reached bots without the `message_content` intent.** Replies and forwards still carried the text of the other message. The server is fixed, and a live test confirmed it.
12. `MESSAGE_DELETE` arrives twice, and an edit with a link preview does too. One copy has no event ID.
13. `GET /messages/:id/reactions/:emoji` and `GET /lanes/:id/pins` leave out `isBot` of the users.
14. `PATCH /messages/:id` ignores `allowed_mentions`.
15. Pinning a message sends no `MESSAGE_UPDATE`. Bots see only the pin notice.
16. History cannot start at a date. A cursor to a message that a single request deleted gives 404.
17. Bots receive mentions in `content` as HTML spans with the display name. **Fixed on 31 December 2026:** veiled.js converts them since commit `e247d93`. The server escapes the names since commit `449a99103`. It was deployed on 31 December 2026.
18. `GET /bots/@me` does not name the owner of the application. This affects `is_owner`.
19. `GET /lanes/:id/permission-overwrites` needs `MANAGE_CHANNELS`, and no other route outside `/api/v10` gives the lane permissions of a member. This affects `has_permissions`.
20. A nickname that contains `@here` or another mentioned name can get a second span inside its own. This comes from reading `formatMentionsInContent`. We did not test it.
21. No interaction answer accepts `allowed_mentions`. A bot that repeats user text in a public answer can notify people.
22. The public reply to a command leaves out `uploadFailures`. The library counts the files instead.
23. A bot cannot download the attachment of a command while the interaction is deferred.
24. `POST /interactions/commands/:id/followups` answers 404 after `update` or `modal`.
25. The component route refuses follow-ups while the interaction is deferred, and the visibility of the deferral is final.
26. The targets of context menus have no `bot` field. The library loads the user.
27. `INTERACTION_CREATE` does not say that a command was used in a thread.
28. Veiled accepts `nsfw`, `contexts`, `integration_types` and localizations for commands but does not use them.
29. Command interactions have numeric IDs and component interactions have UUIDs.
30. **No bot could send a second message after a command.** `POST /interactions/commands/:id/followups` always answered 410 with "The initial interaction acknowledgement deadline has passed." `botCommandResponseRoutes.ts` creates the follow-up without `acknowledgementDeadline`, and `isBotCommandAcknowledgementOpen` reads the missing value as expired. Use `send_message` once, or edit the answer. The first `followup.send()` after `defer()` works, because it completes the deferral. In the live test, follow-ups worked for a menu and a form on a public message. **Fixed on 31 December 2026** with commit `7cdd836c7`. A live test then sent private and public follow-ups, edited them and deleted them.
31. The web client does not request autocomplete. The API route works. The web client shows no suggestions, and the user writes the options as text in their order.
32. A bot cannot create a thread without a message.
33. The list of bans has only the order newest first. There is no route for one ban.
34. A component in a direct message accepts only private follow-ups. Slash commands do not work in direct messages.
35. A bot cannot show typing in a direct message, and the answer to an edit there has no author.
36. The tags of an existing forum post cannot change.
37. A bot cannot load one message of a thread. The history of a thread is oldest first only.
38. **A ban sends no `MEMBER_LEAVE`.** The library removes the member after `MEMBER_BAN`. That event needs the `moderation` intent. Without it, a banned member stays in the cache until the next reconnect.
39. `THREAD_MEMBER_ADD` and `THREAD_MEMBER_REMOVE` arrive twice for a public thread. One copy has no event ID.
40. Direct messages and webhook messages accept no `allowed_mentions`.
41. A bot can cancel a scheduled event but cannot delete it or set its cover.
42. The first presence events arrive after the connection. `on_presence_update` can run at the start without a real change.

43. `GET /invites/:code` is a preview. It has no code, no limits and no ID of the inviter. The library takes the code from the request, and the other values are `None`.
44. Veiled puts the name of a forum post before the text of its first message, with an empty line between them.
45. A bot cannot change its own roles. The server answers 400, because the bot has a role as high as its own.
46. Veiled allows one gateway connection for each bot and shard. A second process with the same token is refused until the first one is gone. The library tries again.
47. The web client shows "No Access" for a mention of a private thread, also to its members.

We found gaps 32 to 42 in the server code. The live tests found gaps 43 to 47.

Observations about veiled.js:

- It does not filter its room cache by shard.
- Its plan still describes cuid IDs and a 3 minute answer time.
- It puts the file before the description in the upload form. The upload route reads the description before it reads the file, so descriptions are probably lost. We did not run veiled.js. With the description first, a live upload kept it.

## Open questions

1. Can the server return one member by ID (gap 6)?
2. Can the server replay new messages (gap 10)?
3. Can `GET /bots/@me` return the owner ID (gap 18)?
4. Can a bot read lane permissions without `manage_lanes` (gap 19)?
5. Can interaction answers accept `allowed_mentions` (gap 21)?

## Decisions

- Leo keeps the names: install `veiled.py`, import `veiled`. The README warns about the unrelated `veiled` package.

## Live test

On 31 December 2026 a test bot logged in to production, loaded one room with one text lane and two roles, and stayed connected for 20 seconds. Veiled replayed one missed `MESSAGE_DELETE` event and accepted the acknowledgement. Reconnects, rate limits, other lane types and room changes were tested only against the fake server.

On 31 December 2026 the interactions ran against production in the test room, through the web client. These parts worked: `tree.sync()` for one room, `fetch_commands()`, a command group with text, user, lane and file options, a context menu, a hybrid command as message and as slash command, string and user menus, a form, private answers, `defer()`, an edit and a deletion of a private answer, a file in an answer, and a layout. Autocomplete worked through the API route. The test confirmed gaps 23 and 30, and it found gap 31. It also found that `original_response()` returned the old text after `edit_message()`. The library now loads the message.

Not tested live: global commands, persistent views after a restart, dynamic items, role, lane and mentionable menus, commands in threads, and answers after more than 5 seconds.

On 31 December 2026 room management ran against production in the test room. These parts worked: loading and searching members, roles, lane options and overwrites, a cloned lane, threads with history and members, forum posts and tags, invites, a webhook, a scheduled event and the presence of the bot. In a direct message, sending, editing, reactions, history, buttons, a form and a reply worked. A slash command got a `Member` for its user and its option. The test found two errors in the library, which are fixed: `fetch_invite()` failed, and `on_thread_update` did not run after the bot's own edit. Not tested live: the member cache and member events, because the bot does not have the `members` intent, and nicknames, timeouts, kicks, bans and the roles of other members.

On 31 December 2026 a bot stayed connected to production for 18 minutes and sent a message every minute. No message was lost. The server restarted twice in that time, and the bot resumed after 2.8 and 2.3 seconds. A longer run was not done.
