from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeAlias

from ..payload import Payload

Acknowledge: TypeAlias = Callable[[str], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class GatewayEvent:
    name: str
    payload: Payload

    @property
    def id(self) -> str | None:
        value = self.payload.get("gateway_event_id")
        return value if isinstance(value, str) and value else None

    @property
    def replayed(self) -> bool:
        return self.payload.get("gateway_event_replayed") is True


Receive: TypeAlias = Callable[[GatewayEvent, Acknowledge], None]
