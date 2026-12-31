from __future__ import annotations

from typing import Self

from .flags import Flag, Flags

__all__ = ("Intents",)


class Intents(Flags):
    """The event groups that the gateway sends to the bot.

    ``members``, ``message_content`` and ``presences`` are privileged. Veiled must approve them for the
    application, or the gateway refuses the connection.
    """

    rooms = Flag(1 << 0)
    members = Flag(1 << 1)
    messages = Flag(1 << 2)
    message_content = Flag(1 << 3)
    reactions = Flag(1 << 4)
    presences = Flag(1 << 5)
    threads = Flag(1 << 6)
    invites = Flag(1 << 7)
    webhooks = Flag(1 << 8)
    polls = Flag(1 << 9)
    moderation = Flag(1 << 10)
    voice_states = Flag(1 << 11)
    scheduled_events = Flag(1 << 12)
    interactions = Flag(1 << 13)
    roles = Flag(1 << 14)
    dm_reactions = Flag(1 << 15)
    dm_messages = Flag(1 << 16)
    dm_polls = Flag(1 << 17)
    dm_typing = Flag(1 << 18)

    @classmethod
    def default(cls) -> Self:
        """Return every intent except the privileged ones."""
        intents = cls.all()
        intents.update(members=False, message_content=False, presences=False)
        return intents
