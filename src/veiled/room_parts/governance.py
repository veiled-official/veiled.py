from __future__ import annotations

from collections.abc import Mapping, Sequence

from ..http import Route
from .base import RoomPart


class RoomGovernance(RoomPart):
    """Soundboard, AutoMod, Audit Logs, Stage Instances, Guild Prune, and Polls (v10)."""

    async def _request_v10(
        self,
        method: str,
        template: str,
        *,
        json: object = None,
        query: Mapping[str, int | str] | None = None,
        reason: str | None = None,
        **parameters: int | str,
    ) -> object:
        route = Route(method, "/api/v10" + template, **parameters)
        return await self._state.http.request(route, json=json, query=query, reason=reason)

    async def fetch_soundboard_sounds(self) -> list[dict[str, object]]:
        """Fetch all guild soundboard sounds."""
        data = await self._request_v10("GET", "/guilds/{guild_id}/soundboard-sounds", guild_id=self.id)
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return [item for item in data["items"] if isinstance(item, dict)]
        return []

    async def send_soundboard_sound(
        self, lane_id: int, sound_id: str, *, source_guild_id: int | None = None
    ) -> None:
        """Play a soundboard sound in a voice or stage lane."""
        body: dict[str, object] = {"sound_id": sound_id}
        if source_guild_id is not None:
            body["source_guild_id"] = str(source_guild_id)
        await self._request_v10(
            "POST", "/channels/{channel_id}/send-soundboard-sound", json=body, channel_id=lane_id
        )

    async def fetch_automod_rules(self) -> list[dict[str, object]]:
        """Fetch all AutoMod rules in the room."""
        data = await self._request_v10("GET", "/guilds/{guild_id}/auto-moderation/rules", guild_id=self.id)
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def create_automod_rule(
        self, rule: Mapping[str, object], *, reason: str | None = None
    ) -> dict[str, object]:
        """Create an AutoMod rule in the room."""
        data = await self._request_v10(
            "POST",
            "/guilds/{guild_id}/auto-moderation/rules",
            json=dict(rule),
            reason=reason,
            guild_id=self.id,
        )
        return data if isinstance(data, dict) else {}

    async def delete_automod_rule(self, rule_id: str, *, reason: str | None = None) -> None:
        """Delete an AutoMod rule by ID."""
        await self._request_v10(
            "DELETE",
            "/guilds/{guild_id}/auto-moderation/rules/{rule_id}",
            reason=reason,
            guild_id=self.id,
            rule_id=rule_id,
        )

    async def fetch_audit_logs(
        self,
        *,
        user_id: int | None = None,
        action_type: int | None = None,
        before: int | None = None,
        limit: int = 50,
    ) -> dict[str, object]:
        """Fetch guild audit log entries."""
        query: dict[str, int | str] = {"limit": limit}
        if user_id is not None:
            query["user_id"] = str(user_id)
        if action_type is not None:
            query["action_type"] = action_type
        if before is not None:
            query["before"] = str(before)
        data = await self._request_v10(
            "GET", "/guilds/{guild_id}/audit-logs", query=query, guild_id=self.id
        )
        return data if isinstance(data, dict) else {}

    async def fetch_stage_instance(self, lane_id: int) -> dict[str, object]:
        """Fetch the active stage instance for a stage lane."""
        data = await self._request_v10("GET", "/stage-instances/{channel_id}", channel_id=lane_id)
        return data if isinstance(data, dict) else {}

    async def create_stage_instance(
        self, lane_id: int, *, topic: str, privacy_level: int = 2
    ) -> dict[str, object]:
        """Start a stage instance on a stage lane."""
        data = await self._request_v10(
            "POST",
            "/stage-instances",
            json={"channel_id": str(lane_id), "topic": topic, "privacy_level": privacy_level},
        )
        return data if isinstance(data, dict) else {}

    async def delete_stage_instance(self, lane_id: int) -> None:
        """Close the active stage instance on a stage lane."""
        await self._request_v10("DELETE", "/stage-instances/{channel_id}", channel_id=lane_id)

    async def estimate_prune_members(
        self, *, days: int = 7, include_roles: Sequence[int] | None = None
    ) -> int:
        """Estimate how many inactive members would be pruned."""
        query: dict[str, int | str] = {"days": days}
        if include_roles:
            query["include_roles"] = ",".join(str(r) for r in include_roles)
        data = await self._request_v10("GET", "/guilds/{guild_id}/prune", query=query, guild_id=self.id)
        if isinstance(data, dict):
            pruned = data.get("pruned")
            if isinstance(pruned, int):
                return pruned
        return 0

    async def prune_members(
        self,
        *,
        days: int = 7,
        compute_prune_count: bool = True,
        include_roles: Sequence[int] | None = None,
    ) -> int | None:
        """Prune inactive members from the room."""
        body: dict[str, object] = {"days": days, "compute_prune_count": compute_prune_count}
        if include_roles:
            body["include_roles"] = [str(r) for r in include_roles]
        data = await self._request_v10("POST", "/guilds/{guild_id}/prune", json=body, guild_id=self.id)
        if isinstance(data, dict):
            pruned = data.get("pruned")
            if isinstance(pruned, int):
                return pruned
        return None

    async def fetch_poll_answer_voters(
        self, lane_id: int, message_id: int, answer_id: int
    ) -> list[dict[str, object]]:
        """Fetch voters for a poll answer."""
        data = await self._request_v10(
            "GET",
            "/channels/{channel_id}/polls/{message_id}/answers/{answer_id}",
            channel_id=lane_id,
            message_id=message_id,
            answer_id=answer_id,
        )
        if isinstance(data, dict) and isinstance(data.get("users"), list):
            return [u for u in data["users"] if isinstance(u, dict)]
        return []

    async def expire_poll(self, lane_id: int, message_id: int) -> dict[str, object]:
        """End a poll immediately."""
        data = await self._request_v10(
            "POST",
            "/channels/{channel_id}/polls/{message_id}/expire",
            channel_id=lane_id,
            message_id=message_id,
        )
        return data if isinstance(data, dict) else {}

    async def fetch_voice_regions(self) -> list[dict[str, object]]:
        """Fetch available voice regions for the room."""
        data = await self._request_v10("GET", "/guilds/{guild_id}/regions", guild_id=self.id)
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def fetch_voice_state(self, user_id: int) -> dict[str, object]:
        """Fetch a member's current voice state."""
        data = await self._request_v10(
            "GET", "/guilds/{guild_id}/voice-states/{user_id}", guild_id=self.id, user_id=user_id
        )
        return data if isinstance(data, dict) else {}

    async def update_own_voice_state(
        self,
        lane_id: int,
        *,
        suppress: bool | None = None,
        request_to_speak_timestamp: str | None = None,
    ) -> None:
        """Update the bot's own stage voice state (raise/lower hand or suppress)."""
        body: dict[str, object] = {"channel_id": str(lane_id)}
        if suppress is not None:
            body["suppress"] = suppress
        if request_to_speak_timestamp is not None:
            body["request_to_speak_timestamp"] = request_to_speak_timestamp
        await self._request_v10("PATCH", "/guilds/{guild_id}/voice-states/@me", json=body, guild_id=self.id)

    async def update_member_voice_state(
        self, user_id: int, lane_id: int, *, suppress: bool
    ) -> None:
        """Promote or suppress a member in a stage channel."""
        await self._request_v10(
            "PATCH",
            "/guilds/{guild_id}/voice-states/{user_id}",
            json={"channel_id": str(lane_id), "suppress": suppress},
            guild_id=self.id,
            user_id=user_id,
        )
