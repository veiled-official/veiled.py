from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest

import veiled
from veiled.embed import read_embed
from veiled.mediatype import media_type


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
    high = veiled.Permissions(bypass_slowmode=True, pin_messages=True, view_lanes=True)
    assert high.value == (1 << 52) | (1 << 51) | (1 << 10)
    assert high.bypass_slowmode
    assert high.pin_messages
    assert high.view_lanes
    assert veiled.Permissions(bypass_slowmode=True).is_subset(high)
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


def test_embed_round_trip() -> None:
    moment = datetime(2026, 12, 31, 12, 30, tzinfo=UTC)
    embed = (
        veiled.Embed(title="T", description="D", url="https://x.test", colour=0xFF0000, timestamp=moment)
        .set_author(name="A", icon_url="https://x.test/a.png")
        .set_footer(text="F")
        .set_image(url="attachment://a.png")
        .add_field(name="1", value="one", inline=False)
        .insert_field_at(0, name="0", value="zero")
    )
    data = embed.to_dict()
    assert data["timestamp"] == "2026-12-31T12:30:00.000Z"
    assert [field["name"] for field in data["fields"]] == ["0", "1"]
    assert veiled.Embed.from_dict(data) == embed
    copy = embed.copy().clear_fields()
    assert len(embed.fields) == 2
    assert copy != embed
    assert len(veiled.Embed(title="abc").add_field(name="d", value="ef")) == 6
    assert not veiled.Embed()


def test_received_embed() -> None:
    embed = read_embed(
        {
            "title": "T",
            "url": "",
            "color": "#ff0000",
            "footerText": "F",
            "imageUrl": "https://x.test/a.png",
            "fields": [{"name": "a", "value": "b", "inline": True}],
        }
    )
    assert embed.to_dict() == {
        "title": "T",
        "color": 0xFF0000,
        "footer": {"text": "F"},
        "image": {"url": "https://x.test/a.png"},
        "fields": [{"name": "a", "value": "b", "inline": True}],
    }


def test_allowed_mentions() -> None:
    assert veiled.AllowedMentions().to_dict() == {
        "parse": ["everyone", "users", "roles"],
        "replied_user": True,
    }
    limited = veiled.AllowedMentions(everyone=False, users=[veiled.Object(5)])
    assert limited.to_dict() == {"parse": ["roles"], "users": ["5"], "replied_user": True}
    merged = limited.merge(veiled.AllowedMentions(roles=False, replied_user=False))
    assert merged.to_dict() == {"parse": [], "users": ["5"], "replied_user": False}


def test_color() -> None:
    assert veiled.Color.from_rgb(255, 0, 16) == veiled.Color(0xFF0010)
    assert str(veiled.Colour.from_str("#00ff00")) == "#00ff00"
    assert veiled.Color(0x010203).to_rgb() == (1, 2, 3)
    with pytest.raises(ValueError, match="between"):
        veiled.Color(1 << 24)


def test_file_refuses_text_mode() -> None:
    with pytest.raises(TypeError, match="binary"):
        veiled.File(io.StringIO("text"))  # type: ignore[arg-type]
    assert veiled.File(b"x").filename == "file.bin"
    assert veiled.File(b"x", "a.png", spoiler=True).uri == "attachment://SPOILER_a.png"


@pytest.mark.parametrize(
    ("name", "kind"), [("a.M4A", "audio/mp4"), ("a.png", "image/png"), ("a", "application/octet-stream")]
)
def test_media_type(name: str, kind: str) -> None:
    assert media_type(name) == kind
