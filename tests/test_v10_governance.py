from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from veiled.http import Route
from veiled.room import Room


class _FakeHTTP:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, object, Mapping[str, int | str] | None]] = []

    async def request(
        self,
        route: Route,
        *,
        json: object = None,
        query: Mapping[str, int | str] | None = None,
        reason: str | None = None,
    ) -> object:
        self.calls.append((route.method, route.path, json, query))
        if route.path.endswith("/soundboard-sounds"):
            return {"items": [{"sound_id": "s-1", "name": "Bell", "volume": 0.5}]}
        if route.path.endswith("/auto-moderation/rules") and route.method == "GET":
            return [{"id": "rule-1", "name": "No Spam"}]
        if route.path.endswith("/audit-logs"):
            return {"audit_log_entries": []}
        if route.path.endswith("/stage-instances/222"):
            return {"id": "si-1", "topic": "AMA"}
        if route.path.endswith("/prune"):
            return {"pruned": 4}
        if "/polls/" in route.path and "/answers/" in route.path:
            return {"users": [{"id": "u-1"}]}
        if route.path.endswith("/expire"):
            return {"id": "333", "poll": {"results": {"is_finalized": True}}}
        return {}


class _FakeState:
    def __init__(self) -> None:
        self.http = _FakeHTTP()


async def test_room_v10_governance_methods() -> None:
    state: Any = _FakeState()
    room = Room(
        state,
        {"id": "111", "name": "Test Room", "ownerId": "999", "permissions": "8"},
        shard_id=0,
    )

    sounds = await room.fetch_soundboard_sounds()
    assert sounds == [{"sound_id": "s-1", "name": "Bell", "volume": 0.5}]
    await room.send_soundboard_sound(222, "s-1")

    rules = await room.fetch_automod_rules()
    assert rules == [{"id": "rule-1", "name": "No Spam"}]

    audit = await room.fetch_audit_logs(limit=10)
    assert audit == {"audit_log_entries": []}

    stage = await room.fetch_stage_instance(222)
    assert stage["topic"] == "AMA"

    assert await room.estimate_prune_members(days=7) == 4
    assert await room.prune_members(days=7) == 4

    voters = await room.fetch_poll_answer_voters(222, 333, 1)
    assert voters == [{"id": "u-1"}]
    expired = await room.expire_poll(222, 333)
    assert expired["id"] == "333"

    assert all(path.startswith("/api/v10/") for _, path, _, _ in state.http.calls)
