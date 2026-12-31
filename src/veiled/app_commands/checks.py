"""Checks for application commands."""

from __future__ import annotations

from collections.abc import Callable, Hashable
from typing import TYPE_CHECKING, Any, TypeVar

from ..access import fetch_lane_permissions, missing_permissions
from ..callables import maybe_await
from ..cooldown import Cooldown
from ..errors import ClientException
from ..permissions import Permissions
from .base import Check, Invokable
from .errors import (
    BotMissingPermissions,
    CommandOnCooldown,
    MissingAnyRole,
    MissingPermissions,
    MissingRole,
    NoPrivateMessage,
)

if TYPE_CHECKING:
    from ..interactions import Interaction
    from ..room import Room

__all__ = (
    "bot_has_permissions",
    "check",
    "cooldown",
    "dynamic_cooldown",
    "has_any_role",
    "has_permissions",
    "has_role",
)

T = TypeVar("T")
KeyFunction = Callable[["Interaction[Any]"], Any]


def check(predicate: Check) -> Callable[[T], T]:
    """Run the command only if ``predicate(interaction)`` is true. It can be a coroutine function."""

    def decorator(target: T) -> T:
        if isinstance(target, Invokable):
            target.checks.append(predicate)
        else:
            target.__dict__.setdefault("__app_command_checks__", []).append(predicate)
        return target

    return decorator


def has_role(item: int | str, /) -> Callable[[T], T]:
    """Require that the user has a role, by ID or by exact name."""

    async def predicate(interaction: Interaction[Any]) -> bool:
        if not _has_role(interaction, item):
            raise MissingRole(item)
        return True

    return check(predicate)


def has_any_role(*items: int | str) -> Callable[[T], T]:
    """Require that the user has one of the roles, by ID or by exact name."""

    async def predicate(interaction: Interaction[Any]) -> bool:
        if not any(_has_role(interaction, item) for item in items):
            raise MissingAnyRole(items)
        return True

    return check(predicate)


def has_permissions(**perms: bool) -> Callable[[T], T]:
    """Require permissions of the user in the lane.

    Veiled does not send the permissions with the interaction. The check loads them, and the bot needs the
    ``manage_lanes`` permission for that. Without it, the check raises :exc:`veiled.ClientException` and the
    command does not run. :func:`default_permissions` works without requests.
    """
    Permissions(**perms)

    async def predicate(interaction: Interaction[Any]) -> bool:
        granted = await fetch_lane_permissions(interaction, _room(interaction), interaction.user.id)
        if missing := missing_permissions(granted, perms):
            raise MissingPermissions(missing)
        return True

    return check(predicate)


def bot_has_permissions(**perms: bool) -> Callable[[T], T]:
    """Require permissions of the bot in the lane. The bot needs ``manage_lanes`` for this check."""
    Permissions(**perms)

    async def predicate(interaction: Interaction[Any]) -> bool:
        if interaction.client.user is None:
            raise ClientException("The bot is not logged in.")
        granted = await fetch_lane_permissions(interaction, _room(interaction), interaction.client.user.id)
        if missing := missing_permissions(granted, perms):
            raise BotMissingPermissions(missing)
        return True

    return check(predicate)


def _by_user(interaction: Interaction[Any]) -> Hashable:
    return interaction.user.id


def cooldown(rate: float, per: float, *, key: KeyFunction | None = _by_user) -> Callable[[T], T]:
    """Allow ``rate`` uses in ``per`` seconds for each key. The default key is the user.

    ``key=None`` gives everyone one shared cooldown.
    """
    original = Cooldown(rate, per)
    return dynamic_cooldown(lambda interaction: original.copy(), key=key)


def dynamic_cooldown(
    factory: Callable[[Interaction[Any]], Any], *, key: KeyFunction | None = _by_user
) -> Callable[[T], T]:
    """Choose the :class:`Cooldown` for each key with a function. ``None`` means no cooldown."""
    buckets: dict[Hashable, Cooldown] = {}

    async def predicate(interaction: Interaction[Any]) -> bool:
        current = interaction.created_at.timestamp()
        for expired in [name for name, bucket in buckets.items() if bucket.is_expired(current)]:
            del buckets[expired]
        name = None if key is None else await maybe_await(key(interaction))
        bucket = buckets.get(name)
        if bucket is None:
            bucket = await maybe_await(factory(interaction))
            if bucket is None:
                return True
            bucket = buckets.setdefault(name, bucket)
        retry_after = bucket.update_rate_limit(current)
        if retry_after is not None:
            raise CommandOnCooldown(bucket, retry_after)
        return True

    return check(predicate)


def _has_role(interaction: Interaction[Any], wanted: int | str) -> bool:
    room = _room(interaction)
    if isinstance(wanted, int):
        return wanted in interaction._role_ids or (
            room.default_role is not None and room.default_role.id == wanted
        )
    roles = [room.get_role(role_id) for role_id in interaction._role_ids]
    return any(role is not None and role.name == wanted for role in roles)


def _room(interaction: Interaction[Any]) -> Room:
    if interaction.room is None:
        raise NoPrivateMessage
    return interaction.room
