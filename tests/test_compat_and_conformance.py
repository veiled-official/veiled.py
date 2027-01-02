from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import aiohttp
import pytest
from yarl import URL

from veiled.compat import (
    DEFAULT_API_BASE_URL,
    DEFAULT_CDN_URL,
    DEFAULT_GATEWAY_URL,
    VeiledV10Client,
    patch_discord_py,
    verify_interaction_signature,
)
from veiled.errors import HTTPException

CONFORMANCE_SERVER = Path(r"F:\Projects\veiled-sdks\veiled-sdk-conformance\server\conformance-server.mjs")


def _make_fake_discord() -> types.ModuleType:
    discord_mod = types.ModuleType("discord")
    http_mod = types.ModuleType("discord.http")
    asset_mod = types.ModuleType("discord.asset")
    gateway_mod = types.ModuleType("discord.gateway")

    class Route:
        BASE: str = "https://discord.com/api/v10"

    class Asset:
        BASE: str = "https://cdn.discordapp.com"

    class DiscordWebSocket:
        DEFAULT_GATEWAY: str = "wss://gateway.discord.gg"

    http_mod.Route = Route  # type: ignore[attr-defined]
    asset_mod.Asset = Asset  # type: ignore[attr-defined]
    gateway_mod.DiscordWebSocket = DiscordWebSocket  # type: ignore[attr-defined]
    gateway_mod.GATEWAY = "wss://gateway.discord.gg"  # type: ignore[attr-defined]

    discord_mod.http = http_mod  # type: ignore[attr-defined]
    discord_mod.asset = asset_mod  # type: ignore[attr-defined]
    discord_mod.gateway = gateway_mod  # type: ignore[attr-defined]
    return discord_mod


def test_patch_discord_py_on_duck_typed_module(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_discord = _make_fake_discord()
    monkeypatch.setitem(sys.modules, "discord", fake_discord)

    result = patch_discord_py()
    assert result.installed is True
    assert fake_discord.http.Route.BASE == DEFAULT_API_BASE_URL
    assert fake_discord.asset.Asset.BASE == DEFAULT_CDN_URL
    assert fake_discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY == DEFAULT_GATEWAY_URL
    assert fake_discord.gateway.GATEWAY == DEFAULT_GATEWAY_URL
    assert "discord.http.Route.BASE" in result.patched
    assert "discord.asset.Asset.BASE" in result.patched
    assert "discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY" in result.patched

    custom = patch_discord_py(
        base_url="http://127.0.0.1:4910/api/v10/",
        gateway_url="ws://127.0.0.1:4910/",
        cdn_url="http://127.0.0.1:4910/cdn/",
        discord_module=fake_discord,
    )
    assert custom.base_url == "http://127.0.0.1:4910/api/v10"
    assert fake_discord.http.Route.BASE == "http://127.0.0.1:4910/api/v10"
    assert fake_discord.asset.Asset.BASE == "http://127.0.0.1:4910/cdn"
    assert fake_discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY == "ws://127.0.0.1:4910"


def test_patch_preserves_discord_py_gateway_url_type() -> None:
    discord_mod = _make_fake_discord()
    discord_mod.gateway.DiscordWebSocket.DEFAULT_GATEWAY = URL("wss://gateway.discord.gg/")
    result = patch_discord_py(discord_module=discord_mod)
    assert result.installed
    assert isinstance(discord_mod.gateway.DiscordWebSocket.DEFAULT_GATEWAY, URL)
    assert discord_mod.gateway.DiscordWebSocket.DEFAULT_GATEWAY.with_query(v=10).host == "gateway.veiled.lol"


def test_patch_real_discord_py_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    discord = pytest.importorskip("discord")
    monkeypatch.setattr(discord.http.Route, "BASE", discord.http.Route.BASE)
    monkeypatch.setattr(discord.asset.Asset, "BASE", discord.asset.Asset.BASE)
    gateway = discord.gateway.DiscordWebSocket
    monkeypatch.setattr(gateway, "DEFAULT_GATEWAY", gateway.DEFAULT_GATEWAY)
    result = patch_discord_py(discord_module=discord)
    assert result.installed
    assert discord.http.Route.BASE == DEFAULT_API_BASE_URL
    assert str(gateway.DEFAULT_GATEWAY.with_query(v=10, encoding="json")) == (
        "wss://gateway.veiled.lol/?v=10&encoding=json"
    )
    assert "discord.http.json_or_text" in result.patched

    class _FakeResp:
        def __init__(self) -> None:
            self.headers = {"content-type": "application/json; charset=utf-8"}

        async def text(self, encoding: str = "utf-8") -> str:
            return '{"id":"100001","username":"bot"}'

    parsed = asyncio.run(discord.http.json_or_text(_FakeResp()))
    assert parsed == {"id": "100001", "username": "bot"}


def test_patch_discord_py_when_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "discord", raising=False)
    real_import = __import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "discord":
            raise ModuleNotFoundError("No module named 'discord'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("importlib.import_module", fake_import)
    result = patch_discord_py()
    assert result.installed is False
    assert result.patched == ()


def test_ed25519_interaction_signature_verification() -> None:
    # RFC 8032 Section 7.1 TEST 1 (empty message)
    pub1 = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    sig1 = (
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
    )
    assert verify_interaction_signature(pub1, sig1, "", b"") is True
    assert VeiledV10Client.verify_interaction_signature(pub1, sig1, "", "") is True
    assert verify_interaction_signature(pub1, sig1, "1700000000", b'{"type":1}') is False

    # RFC 8032 Section 7.1 TEST 2 (1-byte message 0x72 == b"r")
    pub2 = "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c"
    sig2 = (
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
        "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"
    )
    assert verify_interaction_signature(pub2, sig2, "", b"r") is True
    assert verify_interaction_signature(pub2, sig2, "r", b"") is True
    assert verify_interaction_signature(pub2, sig2, "x", b"") is False
    assert verify_interaction_signature("not-hex", sig2, "", b"r") is False


@pytest.mark.skipif(
    not CONFORMANCE_SERVER.exists() or shutil.which("node") is None,
    reason="Node.js or Veiled SDK conformance server not available",
)
async def test_live_conformance_server_v10_rest() -> None:
    server_url = CONFORMANCE_SERVER.as_uri()
    loader = (
        f"import {{ createConformanceServer }} from {json.dumps(server_url)};"
        "const srv = createConformanceServer({ port: 0 });"
        "const info = await srv.start();"
        "console.log(JSON.stringify(info));"
        "process.on('SIGTERM', async () => { await srv.stop(); process.exit(0); });"
    )
    proc = subprocess.Popen(
        ["node", "--input-type=module", "-e", loader],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        ready_line = await asyncio.to_thread(proc.stdout.readline)
        assert ready_line, f"Conformance server failed to start: {proc.stderr.read() if proc.stderr else ''}"
        info = json.loads(ready_line)
        base_url: str = info["baseUrl"]
        report_url: str = info["reportUrl"]

        async with VeiledV10Client("100001.test-secret", base_url=base_url) as api:
            # 1. Users @me + data URI avatar
            me = await api.get_current_user()
            assert me["id"] == "100001"
            updated_me = await api.edit_current_user(
                username="veiled_py_bot",
                avatar="data:image/png;base64,iVBORw0KGgo=",
            )
            assert updated_me["avatar"] == "avatar_hash_1"

            # 2. Guild & Channel
            guild = await api.get_guild("200001")
            assert guild["id"] == "200001"
            channel = await api.get_channel("400001")
            assert channel["id"] == "400001"

            # 3. 429 rate-limit automatic retry
            rl = await api.request("GET", "/test/ratelimit")
            assert rl == {"ok": True}

            # 4. Oversized snowflake ID -> 400 HTTPException
            with pytest.raises(HTTPException) as exc_info:
                await api.get_channel("9" * 25)
            assert exc_info.value.status == 400

            # 5. Messages CRUD + multipart upload + Poll
            msg = await api.create_message("400001", content="hello veiled")
            edited = await api.edit_message("400001", msg["id"], content="edited veiled")
            assert edited["content"] == "edited veiled"
            await api.delete_message("400001", msg["id"], reason="cleanup")

            upload_msg = await api.create_message(
                "400001",
                content="with file",
                files=[("hello.txt", b"hello bytes", "text/plain")],
            )
            assert upload_msg["id"]

            poll_msg = await api.create_message(
                "400001",
                poll={"question": {"text": "Best SDK?"}, "answers": [{"poll_media": {"text": "veiled.py"}}]},
            )
            voters = await api.get_poll_answer_voters("400001", poll_msg["id"], 1)
            assert len(voters) == 1
            expired = await api.expire_poll("400001", poll_msg["id"])
            assert expired["poll"]["results"]["is_finalized"] is True

            # 6. Commands & Permissions v2
            cmds = await api.register_commands("100001", [{"name": "ping", "description": "Ping"}])
            assert cmds[0]["id"] == "600001"
            perms = await api.edit_command_permissions(
                "100001", "200001", cmds[0]["id"], [{"id": "300001", "type": 2, "permission": True}]
            )
            assert len(perms["permissions"]) == 1

            # 7. Members: guilds.join, flags, bulk-ban, prune
            joined = await api.add_guild_member(
                "200001", "300002", access_token="oauth_tok", nick="Newbie", roles=["10"]
            )
            assert joined["user"]["id"] == "300002"
            patched = await api.edit_member(
                "200001", "300002", flags=4, nick="Verified", reason="grant flags"
            )
            assert patched["flags"] == 4
            banned = await api.bulk_ban("200001", ["300002"], delete_message_seconds=60, reason="raid")
            assert banned["banned_users"] == ["300002"]
            est = await api.estimate_prune("200001", days=7)
            assert est["pruned"] == 2
            pruned = await api.prune_members("200001", days=7, reason="inactive cleanup")
            assert pruned["pruned"] == 2

            # 8. Soundboard
            defaults = await api.list_default_soundboard_sounds()
            assert defaults[0]["name"] == "quack"
            created_sound = await api.create_guild_soundboard_sound(
                "200001", name="airhorn", sound="data:audio/ogg;base64,T2dnUw==", volume=0.9
            )
            assert created_sound["sound_id"] == "700001"
            guild_sounds = await api.list_guild_soundboard_sounds("200001")
            assert len(guild_sounds) == 1
            await api.send_soundboard_sound("400001", created_sound["sound_id"])

            # 9. AutoMod, Audit Logs, Stage, Webhooks, Role Connections, Entitlements
            rule = await api.create_automod_rule(
                "200001", {"name": "No Spam", "event_type": 1, "trigger_type": 1}, reason="safety"
            )
            assert rule["id"] == "800001"
            rules = await api.list_automod_rules("200001")
            assert len(rules) == 1

            logs = await api.get_audit_logs("200001", limit=10)
            assert "audit_log_entries" in logs

            stage = await api.create_stage_instance("400002", topic="Town Hall")
            assert stage["id"] == "900001"

            hook = await api.create_webhook("400001", name="Alerts")
            hook_msg = await api.execute_webhook(hook["id"], hook["token"], content="Webhook hello")
            assert hook_msg["content"] == "Webhook hello"

            meta = await api.update_role_connection_metadata(
                "100001", [{"type": 2, "key": "level", "name": "Level", "description": "Player level"}]
            )
            assert len(meta) == 1

            ent = await api.create_test_entitlement("100001", sku_id="999", owner_id="300001")
            assert ent["id"] == "950001"

        async with aiohttp.ClientSession() as session, session.get(report_url) as resp:
            report = await resp.json()

        scenarios = set(report["scenarios"])
        expected = {
            "auth",
            "audit_log_reason",
            "rate_limit_retry",
            "oversized_id_400",
            "get_me",
            "data_uri_avatar",
            "get_guild",
            "get_channel",
            "create_message",
            "edit_message",
            "delete_message",
            "multipart_upload",
            "create_poll",
            "poll_voters",
            "poll_expire",
            "register_commands",
            "command_permissions_v2",
            "guilds_join",
            "patch_member",
            "bulk_ban",
            "guild_prune",
            "soundboard_defaults",
            "soundboard_create",
            "soundboard_list",
            "soundboard_send",
            "automod_create",
            "automod_list",
            "audit_logs",
            "stage_create",
            "webhook_create",
            "webhook_execute",
            "role_connections_meta",
            "entitlement_create",
        }
        assert expected.issubset(scenarios), f"Missing scenarios: {expected - scenarios}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()
