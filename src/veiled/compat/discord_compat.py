from __future__ import annotations

import asyncio
import hashlib
import importlib
import json as json_lib
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from .._version import __version__
from ..errors import Forbidden, HTTPException, NotFound, VeiledServerError

DEFAULT_API_BASE_URL = "https://api.veiled.lol/api/v10"
DEFAULT_GATEWAY_URL = "wss://gateway.veiled.lol"
DEFAULT_CDN_URL = "https://cdn.veiled.lol"

_PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
_USER_AGENT = f"veiled.py/{__version__} Python/{_PYTHON} aiohttp/{aiohttp.__version__}"


@dataclass(frozen=True, slots=True)
class PatchResult:
    """Summary of what :func:`patch_discord_py` patched."""

    installed: bool
    base_url: str
    gateway_url: str
    cdn_url: str
    patched: tuple[str, ...] = field(default_factory=tuple)


def _resolve_submodule(root: Any, name: str) -> Any:
    sub = getattr(root, name, None)
    if sub is not None:
        return sub
    full_name = f"discord.{name}"
    if full_name in sys.modules:
        return sys.modules[full_name]
    try:
        return importlib.import_module(full_name)
    except ModuleNotFoundError:
        return None


def patch_discord_py(
    base_url: str = DEFAULT_API_BASE_URL,
    gateway_url: str = DEFAULT_GATEWAY_URL,
    cdn_url: str = DEFAULT_CDN_URL,
    *,
    discord_module: Any = None,
) -> PatchResult:
    """Patch ``discord.py`` endpoints to point at Veiled without changing bot code.

    Patches ``discord.http.Route.BASE``, ``discord.asset.Asset.BASE``, and gateway URL
    attributes if ``discord`` is installed (or if a duck-typed ``discord`` module is
    present in ``sys.modules`` or passed via ``discord_module``).
    """
    clean_base = base_url.rstrip("/")
    clean_gateway = gateway_url.rstrip("/")
    clean_cdn = cdn_url.rstrip("/")

    mod = discord_module
    if mod is None:
        mod = sys.modules.get("discord")
        if mod is None:
            try:
                mod = importlib.import_module("discord")
            except ModuleNotFoundError:
                return PatchResult(
                    installed=False,
                    base_url=clean_base,
                    gateway_url=clean_gateway,
                    cdn_url=clean_cdn,
                    patched=(),
                )

    patched: list[str] = []

    http_mod = _resolve_submodule(mod, "http")
    route_cls = getattr(http_mod, "Route", None) if http_mod is not None else None
    if route_cls is not None:
        route_cls.BASE = clean_base
        patched.append("discord.http.Route.BASE")
    if http_mod is not None and callable(getattr(http_mod, "json_or_text", None)):
        utils_mod = _resolve_submodule(mod, "utils")
        from_json = getattr(utils_mod, "_from_json", None) if utils_mod is not None else None
        if callable(from_json):

            async def _veiled_json_or_text(response: Any) -> Any:
                text = await response.text(encoding="utf-8")
                content_type = response.headers.get("content-type", "")
                if content_type.split(";", 1)[0].strip().lower() == "application/json":
                    return from_json(text)
                return text

            http_mod.json_or_text = _veiled_json_or_text
            patched.append("discord.http.json_or_text")

    asset_mod = _resolve_submodule(mod, "asset")
    asset_cls = getattr(asset_mod, "Asset", None) if asset_mod is not None else None
    if asset_cls is not None:
        asset_cls.BASE = clean_cdn
        patched.append("discord.asset.Asset.BASE")

    gateway_mod = _resolve_submodule(mod, "gateway")
    if gateway_mod is not None:
        ws_cls = getattr(gateway_mod, "DiscordWebSocket", None)
        if ws_cls is not None:
            current_gateway = getattr(ws_cls, "DEFAULT_GATEWAY", None)
            ws_cls.DEFAULT_GATEWAY = URL(clean_gateway) if isinstance(current_gateway, URL) else clean_gateway
            patched.append("discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY")
        if hasattr(gateway_mod, "GATEWAY"):
            gateway_mod.GATEWAY = clean_gateway
            patched.append("discord.gateway.GATEWAY")

    return PatchResult(
        installed=True,
        base_url=clean_base,
        gateway_url=clean_gateway,
        cdn_url=clean_cdn,
        patched=tuple(patched),
    )


_ED25519_P = (1 << 255) - 19
_ED25519_L = (1 << 252) + 27742317777372353535851937790883648493
_ED25519_D = (-121665 * pow(121666, _ED25519_P - 2, _ED25519_P)) % _ED25519_P
_ED25519_I = pow(2, (_ED25519_P - 1) // 4, _ED25519_P)
_ED25519_BY = (4 * pow(5, _ED25519_P - 2, _ED25519_P)) % _ED25519_P


def _ed25519_xrecover(y: int) -> int | None:
    p = _ED25519_P
    xx = (y * y - 1) * pow(_ED25519_D * y * y + 1, p - 2, p) % p
    x = pow(xx, (p + 3) // 8, p)
    if (x * x - xx) % p != 0:
        x = (x * _ED25519_I) % p
    if (x * x - xx) % p != 0:
        return None
    if x % 2 != 0:
        x = p - x
    return x


_ED25519_BX = _ed25519_xrecover(_ED25519_BY)
assert _ED25519_BX is not None
_ED25519_B: tuple[int, int, int, int] = (
    _ED25519_BX,
    _ED25519_BY,
    1,
    (_ED25519_BX * _ED25519_BY) % _ED25519_P,
)


def _ed25519_point_add(
    p1: tuple[int, int, int, int], p2: tuple[int, int, int, int]
) -> tuple[int, int, int, int]:
    p = _ED25519_P
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % p
    b = ((y1 + x1) * (y2 + x2)) % p
    c = (2 * _ED25519_D * t1 * t2) % p
    d = (2 * z1 * z2) % p
    e = (b - a) % p
    f = (d - c) % p
    g = (d + c) % p
    h = (b + a) % p
    return ((e * f) % p, (g * h) % p, (f * g) % p, (e * h) % p)


def _ed25519_scalar_mul(scalar: int, point: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    result: tuple[int, int, int, int] = (0, 1, 1, 0)
    addend = point
    k = scalar
    while k > 0:
        if k & 1:
            result = _ed25519_point_add(result, addend)
        addend = _ed25519_point_add(addend, addend)
        k >>= 1
    return result


def _ed25519_decode_point(raw: bytes) -> tuple[int, int, int, int] | None:
    if len(raw) != 32:
        return None
    y = int.from_bytes(raw, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    if y >= _ED25519_P:
        return None
    x = _ed25519_xrecover(y)
    if x is None:
        return None
    if x == 0 and sign:
        return None
    if (x & 1) != sign:
        x = _ED25519_P - x
    return (x, y, 1, (x * y) % _ED25519_P)


def _ed25519_point_equal(p1: tuple[int, int, int, int], p2: tuple[int, int, int, int]) -> bool:
    p = _ED25519_P
    x1, y1, z1, _ = p1
    x2, y2, z2, _ = p2
    return (x1 * z2 - x2 * z1) % p == 0 and (y1 * z2 - y2 * z1) % p == 0


def _ed25519_verify_raw(public_key: bytes, signature: bytes, message: bytes) -> bool:
    if len(public_key) != 32 or len(signature) != 64:
        return False
    a_point = _ed25519_decode_point(public_key)
    r_point = _ed25519_decode_point(signature[:32])
    if a_point is None or r_point is None:
        return False
    s_int = int.from_bytes(signature[32:], "little")
    if s_int >= _ED25519_L:
        return False
    h_digest = hashlib.sha512(signature[:32] + public_key + message).digest()
    k = int.from_bytes(h_digest, "little") % _ED25519_L
    lhs = _ed25519_scalar_mul(s_int, _ED25519_B)
    rhs = _ed25519_point_add(r_point, _ed25519_scalar_mul(k, a_point))
    return _ed25519_point_equal(lhs, rhs)


def verify_interaction_signature(
    public_key_hex: str,
    signature_hex: str,
    timestamp: str,
    body: bytes | str,
) -> bool:
    """Verify an Ed25519 HTTP interaction signature (``X-Signature-Ed25519`` + ``X-Signature-Timestamp``)."""
    try:
        public_key = bytes.fromhex(public_key_hex)
        signature = bytes.fromhex(signature_hex)
    except ValueError:
        return False
    if len(public_key) != 32 or len(signature) != 64:
        return False
    body_bytes = body.encode("utf-8") if isinstance(body, str) else body
    message = timestamp.encode("utf-8") + body_bytes
    return _ed25519_verify_raw(public_key, signature, message)


def _raise_for_status(status: int, reason: str | None, body: Any, retry_after: float | None) -> None:
    text = reason or f"HTTP {status}"
    code: str | None = None
    if isinstance(body, Mapping):
        raw_message = body.get("message")
        if isinstance(raw_message, str) and raw_message:
            text = raw_message
        raw_code = body.get("code")
        if raw_code is not None:
            code = str(raw_code)
    if status == 403:
        raise Forbidden(status, text, code=code, retry_after=retry_after)
    if status == 404:
        raise NotFound(status, text, code=code, retry_after=retry_after)
    if status >= 500:
        raise VeiledServerError(status, text, code=code, retry_after=retry_after)
    raise HTTPException(status, text, code=code, retry_after=retry_after)


def _extract_retry_after(body: Any, header_value: str | None) -> float:
    if isinstance(body, Mapping):
        raw = body.get("retry_after")
        if isinstance(raw, int | float):
            return max(0.0, float(raw))
    if header_value is not None:
        try:
            return max(0.0, float(header_value))
        except ValueError:
            pass
    return 0.5


class VeiledV10Client:
    """Lightweight async REST v10 client for Veiled with 429 retry and audit-log reason support."""

    def __init__(
        self,
        token: str,
        *,
        base_url: str = DEFAULT_API_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 5,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        clean_token = token.strip()
        if clean_token.startswith("Bot "):
            clean_token = clean_token[4:].strip()
        self.token = clean_token
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self._external_session = session is not None
        self._session = session

    async def __aenter__(self) -> VeiledV10Client:
        self._ensure_session()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar())
            self._external_session = False
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._external_session and not self._session.closed:
            await self._session.close()

    @staticmethod
    def verify_interaction_signature(
        public_key_hex: str,
        signature_hex: str,
        timestamp: str,
        body: bytes | str,
    ) -> bool:
        """Verify an Ed25519 HTTP interaction signature."""
        return verify_interaction_signature(public_key_hex, signature_hex, timestamp, body)

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, str | int] | None = None,
        data: aiohttp.FormData | None = None,
        reason: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Send a REST v10 request with automatic 429 retry and optional ``X-Audit-Log-Reason``."""
        session = self._ensure_session()
        url = f"{self.base_url}/{path.lstrip('/')}"
        req_headers: dict[str, str] = {
            "Authorization": f"Bot {self.token}",
            "User-Agent": _USER_AGENT,
        }
        if reason is not None:
            req_headers["X-Audit-Log-Reason"] = quote(reason)
        if headers:
            req_headers.update(headers)

        client_timeout = aiohttp.ClientTimeout(total=self.timeout)
        attempts = max(1, self.max_retries + 1)

        for attempt in range(attempts):
            kwargs: dict[str, Any] = {
                "headers": req_headers,
                "params": params,
                "timeout": client_timeout,
                "allow_redirects": False,
            }
            if data is not None:
                kwargs["data"] = data
            elif json is not None:
                kwargs["json"] = json
            else:
                kwargs["skip_auto_headers"] = ("Content-Type",)

            async with session.request(method, url, **kwargs) as response:
                raw = await response.read()
                parsed: Any = None
                if raw:
                    try:
                        parsed = json_lib.loads(raw.decode("utf-8"))
                    except (UnicodeDecodeError, json_lib.JSONDecodeError):
                        parsed = raw.decode("utf-8", errors="replace")

                if response.status == 429 and attempt < attempts - 1:
                    retry_after = _extract_retry_after(parsed, response.headers.get("Retry-After"))
                    await asyncio.sleep(retry_after)
                    continue

                if 200 <= response.status < 300:
                    return parsed

                retry_val: float | None = None
                if response.status == 429:
                    retry_val = _extract_retry_after(parsed, response.headers.get("Retry-After"))
                _raise_for_status(response.status, response.reason, parsed, retry_val)

        return None

    async def get_current_user(self) -> dict[str, Any]:
        result = await self.request("GET", "/users/@me")
        return dict(result) if isinstance(result, Mapping) else {}

    async def edit_current_user(
        self, *, username: str | None = None, avatar: str | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if username is not None:
            payload["username"] = username
        if avatar is not None:
            payload["avatar"] = avatar
        result = await self.request("PATCH", "/users/@me", json=payload)
        return dict(result) if isinstance(result, Mapping) else {}

    async def get_guild(self, guild_id: int | str) -> dict[str, Any]:
        result = await self.request("GET", f"/guilds/{guild_id}")
        return dict(result) if isinstance(result, Mapping) else {}

    async def get_channel(self, channel_id: int | str) -> dict[str, Any]:
        result = await self.request("GET", f"/channels/{channel_id}")
        return dict(result) if isinstance(result, Mapping) else {}

    async def create_message(
        self,
        channel_id: int | str,
        *,
        content: str | None = None,
        embeds: Sequence[Mapping[str, Any]] | None = None,
        components: Sequence[Mapping[str, Any]] | None = None,
        poll: Mapping[str, Any] | None = None,
        files: Sequence[tuple[str, bytes, str]] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if content is not None:
            payload["content"] = content
        if embeds is not None:
            payload["embeds"] = [dict(e) for e in embeds]
        if components is not None:
            payload["components"] = [dict(c) for c in components]
        if poll is not None:
            payload["poll"] = dict(poll)

        if files:
            form = aiohttp.FormData()
            form.add_field("payload_json", json_lib.dumps(payload), content_type="application/json")
            for idx, (filename, file_bytes, content_type) in enumerate(files):
                form.add_field(f"files[{idx}]", file_bytes, filename=filename, content_type=content_type)
            result = await self.request("POST", f"/channels/{channel_id}/messages", data=form)
        else:
            result = await self.request("POST", f"/channels/{channel_id}/messages", json=payload)
        return dict(result) if isinstance(result, Mapping) else {}

    async def edit_message(
        self,
        channel_id: int | str,
        message_id: int | str,
        *,
        content: str | None = None,
        embeds: Sequence[Mapping[str, Any]] | None = None,
        components: Sequence[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if content is not None:
            payload["content"] = content
        if embeds is not None:
            payload["embeds"] = [dict(e) for e in embeds]
        if components is not None:
            payload["components"] = [dict(c) for c in components]
        result = await self.request("PATCH", f"/channels/{channel_id}/messages/{message_id}", json=payload)
        return dict(result) if isinstance(result, Mapping) else {}

    async def delete_message(
        self, channel_id: int | str, message_id: int | str, *, reason: str | None = None
    ) -> None:
        await self.request("DELETE", f"/channels/{channel_id}/messages/{message_id}", reason=reason)

    async def get_poll_answer_voters(
        self, channel_id: int | str, message_id: int | str, answer_id: int
    ) -> list[dict[str, Any]]:
        result = await self.request("GET", f"/channels/{channel_id}/polls/{message_id}/answers/{answer_id}")
        if isinstance(result, Mapping) and isinstance(result.get("users"), list):
            return [dict(u) for u in result["users"] if isinstance(u, Mapping)]
        return []

    async def expire_poll(self, channel_id: int | str, message_id: int | str) -> dict[str, Any]:
        result = await self.request("POST", f"/channels/{channel_id}/polls/{message_id}/expire")
        return dict(result) if isinstance(result, Mapping) else {}

    async def register_commands(
        self, application_id: int | str, commands: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        result = await self.request(
            "PUT", f"/applications/{application_id}/commands", json=[dict(c) for c in commands]
        )
        if isinstance(result, list):
            return [dict(c) for c in result if isinstance(c, Mapping)]
        return []

    async def edit_command_permissions(
        self,
        application_id: int | str,
        guild_id: int | str,
        command_id: int | str,
        permissions: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        result = await self.request(
            "PUT",
            f"/applications/{application_id}/guilds/{guild_id}/commands/{command_id}/permissions",
            json={"permissions": [dict(p) for p in permissions]},
        )
        return dict(result) if isinstance(result, Mapping) else {}

    async def add_guild_member(
        self,
        guild_id: int | str,
        user_id: int | str,
        *,
        access_token: str,
        nick: str | None = None,
        roles: Sequence[int | str] | None = None,
        mute: bool | None = None,
        deaf: bool | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"access_token": access_token}
        if nick is not None:
            payload["nick"] = nick
        if roles is not None:
            payload["roles"] = [str(r) for r in roles]
        if mute is not None:
            payload["mute"] = mute
        if deaf is not None:
            payload["deaf"] = deaf
        result = await self.request("PUT", f"/guilds/{guild_id}/members/{user_id}", json=payload)
        return dict(result) if isinstance(result, Mapping) else {}

    async def edit_member(
        self,
        guild_id: int | str,
        user_id: int | str,
        *,
        nick: str | None = None,
        roles: Sequence[int | str] | None = None,
        flags: int | None = None,
        communication_disabled_until: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if nick is not None:
            payload["nick"] = nick
        if roles is not None:
            payload["roles"] = [str(r) for r in roles]
        if flags is not None:
            payload["flags"] = flags
        if communication_disabled_until is not None:
            payload["communication_disabled_until"] = communication_disabled_until
        result = await self.request(
            "PATCH", f"/guilds/{guild_id}/members/{user_id}", json=payload, reason=reason
        )
        return dict(result) if isinstance(result, Mapping) else {}

    async def bulk_ban(
        self,
        guild_id: int | str,
        user_ids: Sequence[int | str],
        *,
        delete_message_seconds: int = 0,
        reason: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "user_ids": [str(u) for u in user_ids],
            "delete_message_seconds": delete_message_seconds,
        }
        result = await self.request("POST", f"/guilds/{guild_id}/bulk-ban", json=payload, reason=reason)
        return dict(result) if isinstance(result, Mapping) else {}

    async def estimate_prune(
        self, guild_id: int | str, *, days: int = 7, include_roles: Sequence[int | str] | None = None
    ) -> dict[str, Any]:
        params: dict[str, str | int] = {"days": days}
        if include_roles:
            params["include_roles"] = ",".join(str(r) for r in include_roles)
        result = await self.request("GET", f"/guilds/{guild_id}/prune", params=params)
        return dict(result) if isinstance(result, Mapping) else {}

    async def prune_members(
        self,
        guild_id: int | str,
        *,
        days: int = 7,
        compute_prune_count: bool = True,
        include_roles: Sequence[int | str] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"days": days, "compute_prune_count": compute_prune_count}
        if include_roles:
            payload["include_roles"] = [str(r) for r in include_roles]
        result = await self.request("POST", f"/guilds/{guild_id}/prune", json=payload, reason=reason)
        return dict(result) if isinstance(result, Mapping) else {}

    async def list_default_soundboard_sounds(self) -> list[dict[str, Any]]:
        result = await self.request("GET", "/soundboard-default-sounds")
        if isinstance(result, list):
            return [dict(s) for s in result if isinstance(s, Mapping)]
        return []

    async def list_guild_soundboard_sounds(self, guild_id: int | str) -> list[dict[str, Any]]:
        result = await self.request("GET", f"/guilds/{guild_id}/soundboard-sounds")
        if isinstance(result, Mapping) and isinstance(result.get("items"), list):
            return [dict(s) for s in result["items"] if isinstance(s, Mapping)]
        return []

    async def create_guild_soundboard_sound(
        self,
        guild_id: int | str,
        *,
        name: str,
        sound: str,
        volume: float = 1.0,
        emoji_id: str | None = None,
        emoji_name: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name, "sound": sound, "volume": volume}
        if emoji_id is not None:
            payload["emoji_id"] = emoji_id
        if emoji_name is not None:
            payload["emoji_name"] = emoji_name
        result = await self.request(
            "POST", f"/guilds/{guild_id}/soundboard-sounds", json=payload, reason=reason
        )
        return dict(result) if isinstance(result, Mapping) else {}

    async def send_soundboard_sound(
        self, channel_id: int | str, sound_id: str, *, source_guild_id: int | str | None = None
    ) -> None:
        payload: dict[str, Any] = {"sound_id": sound_id}
        if source_guild_id is not None:
            payload["source_guild_id"] = str(source_guild_id)
        await self.request("POST", f"/channels/{channel_id}/send-soundboard-sound", json=payload)

    async def list_automod_rules(self, guild_id: int | str) -> list[dict[str, Any]]:
        result = await self.request("GET", f"/guilds/{guild_id}/auto-moderation/rules")
        if isinstance(result, list):
            return [dict(r) for r in result if isinstance(r, Mapping)]
        return []

    async def create_automod_rule(
        self, guild_id: int | str, rule: Mapping[str, Any], *, reason: str | None = None
    ) -> dict[str, Any]:
        result = await self.request(
            "POST", f"/guilds/{guild_id}/auto-moderation/rules", json=dict(rule), reason=reason
        )
        return dict(result) if isinstance(result, Mapping) else {}

    async def delete_automod_rule(
        self, guild_id: int | str, rule_id: int | str, *, reason: str | None = None
    ) -> None:
        await self.request("DELETE", f"/guilds/{guild_id}/auto-moderation/rules/{rule_id}", reason=reason)

    async def get_audit_logs(
        self,
        guild_id: int | str,
        *,
        user_id: int | str | None = None,
        action_type: int | None = None,
        before: int | str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        params: dict[str, str | int] = {"limit": limit}
        if user_id is not None:
            params["user_id"] = str(user_id)
        if action_type is not None:
            params["action_type"] = action_type
        if before is not None:
            params["before"] = str(before)
        result = await self.request("GET", f"/guilds/{guild_id}/audit-logs", params=params)
        return dict(result) if isinstance(result, Mapping) else {}

    async def create_stage_instance(
        self,
        channel_id: int | str,
        *,
        topic: str,
        privacy_level: int = 2,
        reason: str | None = None,
    ) -> dict[str, Any]:
        payload = {"channel_id": str(channel_id), "topic": topic, "privacy_level": privacy_level}
        result = await self.request("POST", "/stage-instances", json=payload, reason=reason)
        return dict(result) if isinstance(result, Mapping) else {}

    async def get_stage_instance(self, channel_id: int | str) -> dict[str, Any]:
        result = await self.request("GET", f"/stage-instances/{channel_id}")
        return dict(result) if isinstance(result, Mapping) else {}

    async def delete_stage_instance(self, channel_id: int | str, *, reason: str | None = None) -> None:
        await self.request("DELETE", f"/stage-instances/{channel_id}", reason=reason)

    async def create_webhook(
        self,
        channel_id: int | str,
        *,
        name: str,
        avatar: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name}
        if avatar is not None:
            payload["avatar"] = avatar
        result = await self.request("POST", f"/channels/{channel_id}/webhooks", json=payload, reason=reason)
        return dict(result) if isinstance(result, Mapping) else {}

    async def execute_webhook(
        self,
        webhook_id: int | str,
        webhook_token: str,
        *,
        content: str | None = None,
        embeds: Sequence[Mapping[str, Any]] | None = None,
        username: str | None = None,
        wait: bool = True,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if content is not None:
            payload["content"] = content
        if embeds is not None:
            payload["embeds"] = [dict(e) for e in embeds]
        if username is not None:
            payload["username"] = username
        params: dict[str, str | int] = {"wait": "true"} if wait else {}
        result = await self.request(
            "POST", f"/webhooks/{webhook_id}/{webhook_token}", json=payload, params=params or None
        )
        return dict(result) if isinstance(result, Mapping) else {}

    async def update_role_connection_metadata(
        self, application_id: int | str, metadata: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        result = await self.request(
            "PUT",
            f"/applications/{application_id}/role-connections/metadata",
            json=[dict(item) for item in metadata],
        )
        if isinstance(result, list):
            return [dict(item) for item in result if isinstance(item, Mapping)]
        return []

    async def create_test_entitlement(
        self,
        application_id: int | str,
        *,
        sku_id: int | str,
        owner_id: int | str,
        owner_type: int = 1,
    ) -> dict[str, Any]:
        payload = {"sku_id": str(sku_id), "owner_id": str(owner_id), "owner_type": owner_type}
        result = await self.request("POST", f"/applications/{application_id}/entitlements", json=payload)
        return dict(result) if isinstance(result, Mapping) else {}
