from __future__ import annotations

from .flags import Flag, Flags

__all__ = ("Permissions",)


class Permissions(Flags):
    """A set of Veiled permissions. ``value`` is the raw bit field."""

    create_invite = Flag(1 << 0)
    kick_members = Flag(1 << 1)
    ban_members = Flag(1 << 2)
    administrator = Flag(1 << 3)
    manage_lanes = Flag(1 << 4)
    manage_room = Flag(1 << 5)
    add_reactions = Flag(1 << 6)
    view_audit_log = Flag(1 << 7)
    priority_speaker = Flag(1 << 8)
    stream = Flag(1 << 9)
    view_lanes = Flag(1 << 10)
    send_messages = Flag(1 << 11)
    send_tts_messages = Flag(1 << 12)
    manage_messages = Flag(1 << 13)
    embed_links = Flag(1 << 14)
    attach_files = Flag(1 << 15)
    read_message_history = Flag(1 << 16)
    mention_everyone = Flag(1 << 17)
    external_emojis = Flag(1 << 18)
    view_room_insights = Flag(1 << 19)
    connect = Flag(1 << 20)
    speak = Flag(1 << 21)
    mute_members = Flag(1 << 22)
    deafen_members = Flag(1 << 23)
    move_members = Flag(1 << 24)
    use_voice_activation = Flag(1 << 25)
    change_nickname = Flag(1 << 26)
    manage_nicknames = Flag(1 << 27)
    manage_roles = Flag(1 << 28)
    manage_webhooks = Flag(1 << 29)
    manage_expressions = Flag(1 << 30)
    use_application_commands = Flag(1 << 31)
    request_to_speak = Flag(1 << 32)
    manage_events = Flag(1 << 33)
    manage_threads = Flag(1 << 34)
    create_public_threads = Flag(1 << 35)
    create_private_threads = Flag(1 << 36)
    external_stickers = Flag(1 << 37)
    send_messages_in_threads = Flag(1 << 38)
    use_embedded_activities = Flag(1 << 39)
    moderate_members = Flag(1 << 40)
    view_creator_monetization_analytics = Flag(1 << 41)
    use_soundboard = Flag(1 << 42)
    create_expressions = Flag(1 << 43)
    create_events = Flag(1 << 44)
    use_external_sounds = Flag(1 << 45)
    send_voice_messages = Flag(1 << 46)
    send_polls = Flag(1 << 49)
    use_external_apps = Flag(1 << 50)
    pin_messages = Flag(1 << 51)
    bypass_slowmode = Flag(1 << 52)

    def is_subset(self, other: Permissions) -> bool:
        """Return whether ``other`` has every permission of this set."""
        return self.value & other.value == self.value

    def is_superset(self, other: Permissions) -> bool:
        """Return whether this set has every permission of ``other``."""
        return self.value & other.value == other.value

    __le__ = is_subset
    __ge__ = is_superset

    def __lt__(self, other: Permissions) -> bool:
        return self <= other and self != other

    def __gt__(self, other: Permissions) -> bool:
        return self >= other and self != other
