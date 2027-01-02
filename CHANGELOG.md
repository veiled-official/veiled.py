# Changelog

## 0.1.0a3

- Handle charset-qualified JSON responses in the Discord.py compatibility patch.

## 0.1.0a2

- Include the `veiled.compat` Discord.py endpoint patcher, v10 REST helpers, and migration guide in the distribution.
- Add a reference bot and local compatibility tests.

## 0.1.0a1

New `Room` methods, on the v10 API:

- Soundboard: list and send sounds.
- AutoMod: list, create and delete rules.
- Audit log: fetch entries.
- Stages: fetch, create and delete stage instances.
- Pruning: estimate and prune members.
- Polls: fetch answer voters and end a poll.
- Voice: list regions, fetch voice states, update your own or a member's state.

## 0.1.0a0

The first alpha.

- Client, gateway with reconnects and replay, REST with rate limits, and a cache of rooms, lanes and roles.
- Messages, replies, reactions, pins, files, embeds and history.
- `ext.commands` and `ext.tasks`.
- Slash commands, context menus, buttons, menus, forms and layouts.
- Members, roles, moderation, overwrites, threads, forums, invites, webhooks, scheduled events, direct messages and presence.
