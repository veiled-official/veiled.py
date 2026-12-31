from __future__ import annotations

from datetime import UTC, datetime

import pytest

import veiled


def test_intents() -> None:
    assert veiled.Intents.all().value == (1 << 19) - 1
    default = veiled.Intents.default()
    assert veiled.Intents.all() ^ default == veiled.Intents(
        members=True, presences=True, message_content=True
    )
    assert default.messages
    default.message_content = True
    assert default.message_content
    with pytest.raises(TypeError):
        veiled.Intents(guilds=True)


def test_permissions() -> None:
    permissions = veiled.Permissions(send_messages=True)
    assert permissions.send_messages
    assert not permissions.administrator
    permissions.update(administrator=True)
    assert permissions.administrator
    with pytest.raises(TypeError):
        permissions.update(manage_guild=True)


def test_snowflake_time() -> None:
    created = datetime(2026, 12, 23, tzinfo=UTC)
    identifier = (int(created.timestamp() * 1000) - 1420070400000) << 22
    assert veiled.Object(identifier).created_at == created


def test_object_equality() -> None:
    assert veiled.Object(5) == veiled.Object(5)
    assert veiled.Object(5) != veiled.Object(6)
    assert len({veiled.Object(5), veiled.Object(5)}) == 1
