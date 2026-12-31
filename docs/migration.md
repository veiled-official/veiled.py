# Come from discord.py

Most code moves with three changes: the import, the names below, and the options that Veiled does not have. An option or an event that Veiled does not have raises `TypeError` or `UnsupportedFeature`. It is never ignored.

## Names

| discord.py | veiled.py |
| --- | --- |
| `import discord` | `import veiled` |
| `from discord.ext import commands, tasks` | `from veiled.ext import commands, tasks` |
| `Guild`, `message.guild`, `client.guilds` | `Room`, `message.room`, `client.rooms` |
| `TextChannel`, `message.channel`, `ctx.channel` | `TextLane`, `message.lane`, `ctx.lane` |
| `VoiceChannel`, `StageChannel`, `ForumChannel`, `CategoryChannel` | `VoiceLane`, `StageLane`, `ForumLane`, `CategoryLane` |
| `DMChannel`, `user.dm_channel` | `DMLane`, `user.dm_lane` |
| `client.get_channel()`, `get_guild()` | `client.get_lane()`, `get_room()` |
| `guild.create_text_channel()` | `room.create_text_lane()` |
| `Intents.guilds` | `Intents.rooms` |
| `view_channel`, `manage_channels`, `manage_guild` | `view_lanes`, `manage_lanes`, `manage_room` |
| `member.guild_permissions` | `member.room_permissions` |
| `commands.guild_only()`, `has_guild_permissions()` | `commands.room_only()`, `has_room_permissions()` |
| `BucketType.guild`, `BucketType.channel` | `BucketType.room`, `BucketType.lane` |
| `TextChannelConverter`, `GuildConverter` | `TextLaneConverter`, `RoomConverter` |
| `tree.sync(guild=...)`, `app_commands.guilds()` | `tree.sync(room=...)`, `app_commands.rooms()` |
| `ui.ChannelSelect(channel_types=...)` | `ui.LaneSelect(lane_types=...)` |
| `on_guild_join`, `on_guild_remove` | `on_room_join`, `on_room_remove` |
| `on_guild_channel_create` | `on_lane_create` |
| `on_guild_role_create` | `on_role_create` |
| `DiscordException`, `DiscordServerError` | `VeiledException`, `VeiledServerError` |

There are no aliases for the old names. `Client`, `Intents`, `Member`, `Role`, `Message`, `Embed`, `File`, `Thread`, `Webhook`, `Invite`, `commands.Bot`, `Cog`, `tasks.loop`, `app_commands` and `ui` keep their names.

## Before

```python
import discord
from discord.ext import commands

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot("!", intents=intents)


@bot.command()
@commands.guild_only()
async def where(ctx):
    await ctx.send(f"{ctx.channel.name} in {ctx.guild.name}")
```

## After

```python
import veiled
from veiled.ext import commands

intents = veiled.Intents.default()
intents.message_content = True
bot = commands.Bot("!", intents=intents)


@bot.command()
@commands.room_only()
async def where(ctx):
    await ctx.send(f"{ctx.lane.name} in {ctx.room.name}")
```

## Messages

- `message.content` is empty without the `message_content` intent, also for mentions of the bot and for its own messages.
- `message.author` is a `Member` only with the `members` intent.
- `history()` leaves out messages in threads. It takes messages as limits, not dates.
- `edit()`, direct messages, webhooks and answers to interactions have no `allowed_mentions`. Do not repeat user text there without a check.
- `send()` has no `tts`, `stickers`, `poll`, `silent` and `suppress_embeds`.
- `Attachment.url` stops working after about an hour.
- Veiled does not send missed new messages again after a reconnect.
- The client can receive an event again after a restart.
- Only one process can use a token and a shard at the same time. A second one waits until the first one is gone.

## Commands

- Text commands need the `message_content` intent, also with a mention as the prefix.
- `has_permissions` needs `manage_lanes` for the bot, because Veiled shows the overwrites of a lane only then. `has_room_permissions` does not.
- `is_owner` needs `owner_id` or `owner_ids`.
- Slash commands do not work in direct messages. Buttons, menus and forms do.
- `defer()` fixes the visibility of the next message.
- `nsfw=True` and translations of commands are not available.

## Rooms

- `room.members` is empty without the `members` intent. `room.fetch_member()` works without it.
- `edit()` returns the new version of a lane, a role, a thread or a member. The old object changes only when the event arrives.
- A new thread needs a message: `message.create_thread(name="Plans")`.
- Veiled puts the name of a forum post before the text of its first message.
- A bot cannot change its own roles.
- `unban()`, `lane.delete()` and the end of a timeout take no `reason`.
- A scheduled event can be cancelled, not deleted.
- `client.fetch_invite()` gives a preview. Its limits, roles and inviter are `None`.

## Not available

Voice, `AutoShardedClient`, polls, AutoMod, the audit log, emoji and sticker management, `Guild.edit()`, `permissions_for()`, bulk bans, `Webhook.from_url()` and the events for typing, voice and polls.

`on_socket_event(name, payload)` receives every gateway event, also those that the library does not handle.
