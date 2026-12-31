from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, NamedTuple

from .member import read_time
from .payload import Payload, optional_str, read_id
from .user import User

if TYPE_CHECKING:
    from .state.connection import ConnectionState

__all__ = ("BanEntry",)


class BanEntry(NamedTuple):
    """A ban. ``expires_at`` is ``None`` for a ban without an end."""

    user: User
    reason: str | None
    created_at: datetime | None
    expires_at: datetime | None


def read_ban(state: ConnectionState, data: Payload) -> BanEntry:
    user_id = read_id(data, "userId")
    details = data.get("user")
    fallback = {"id": str(user_id), "username": "Deleted User"}
    user = state.users.get(user_id) or User(state, details if isinstance(details, dict) else fallback)
    return BanEntry(
        user, optional_str(data, "reason"), read_time(data, "createdAt"), read_time(data, "expiresAt")
    )
