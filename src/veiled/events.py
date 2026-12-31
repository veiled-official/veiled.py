from __future__ import annotations

from .errors import UnsupportedFeature

RENAMED_EVENTS = {
    "guild_join": "room_join",
    "guild_remove": "room_remove",
    "guild_update": "room_update",
    "guild_channel_create": "lane_create",
    "guild_channel_delete": "lane_delete",
    "guild_channel_update": "lane_update",
    "guild_role_create": "role_create",
    "guild_role_delete": "role_delete",
    "guild_role_update": "role_update",
    "socket_event_type": "socket_event",
    "socket_raw_receive": "socket_event",
}

UNSUPPORTED_EVENTS = frozenset(
    """
    app_command_completion audit_log_entry_create automod_action automod_rule_create automod_rule_delete
    automod_rule_update command command_completion command_error entitlement_create
    entitlement_delete entitlement_update guild_available guild_channel_pins_update guild_emojis_update
    guild_integrations_update guild_stickers_update guild_unavailable integration_create integration_update
    interaction invite_create invite_delete invite_update member_ban member_join member_remove member_unban
    member_update poll_vote_add poll_vote_remove presence_update
    private_channel_pins_update private_channel_update raw_app_command_permissions_update
    raw_integration_delete raw_member_remove
    raw_poll_vote_add raw_poll_vote_remove raw_presence_update
    raw_thread_delete raw_thread_member_remove raw_thread_update
    raw_typing room_emojis_update
    room_stickers_update scheduled_event_create scheduled_event_delete scheduled_event_update
    scheduled_event_user_add scheduled_event_user_remove shard_connect shard_disconnect shard_ready
    shard_resumed socket_raw_send soundboard_sound_create soundboard_sound_delete soundboard_sound_update
    stage_instance_create stage_instance_delete stage_instance_update subscription_create
    subscription_delete subscription_update thread_create thread_delete thread_join thread_member_join
    thread_member_remove thread_remove thread_update typing user_update voice_channel_effect
    voice_state_update webhooks_update
    """.split()
)


def assert_supported_event(name: str, extra: frozenset[str] = frozenset()) -> None:
    """Refuse an event that would never arrive, so that its handler does not stay silent."""
    if name in RENAMED_EVENTS:
        raise UnsupportedFeature(f"Veiled has no on_{name} event. Use on_{RENAMED_EVENTS[name]}.")
    if name in UNSUPPORTED_EVENTS and name not in extra:
        raise UnsupportedFeature(
            f"This version of veiled.py does not dispatch on_{name}. Use on_socket_event."
        )
