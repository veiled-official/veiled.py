from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar

from ...access import MemberAccess, fetch_lane_permissions, fetch_member_access, missing_permissions
from ...callables import Callback, maybe_await, require_coroutine
from ...errors import ClientException
from ...permissions import Permissions
from ...room import Room
from ...user import User
from .context import Context
from .cooldowns import BucketType, Cooldown, CooldownMapping, MaxConcurrency
from .core import Command
from .errors import (
    BotMissingAnyRole,
    BotMissingPermissions,
    BotMissingRole,
    CheckAnyFailure,
    CheckFailure,
    MissingAnyRole,
    MissingPermissions,
    MissingRole,
    NoPrivateMessage,
    NotOwner,
    NSFWLaneRequired,
    PrivateMessageOnly,
)
from .hooks import InvokeHooks

if TYPE_CHECKING:
    from collections.abc import Hashable

__all__ = (
    "after_invoke",
    "before_invoke",
    "bot_has_any_role",
    "bot_has_permissions",
    "bot_has_role",
    "bot_has_room_permissions",
    "check",
    "check_any",
    "cooldown",
    "dm_only",
    "dynamic_cooldown",
    "has_any_role",
    "has_permissions",
    "has_role",
    "has_room_permissions",
    "is_nsfw",
    "is_owner",
    "max_concurrency",
    "room_only",
)

TargetT = TypeVar("TargetT", bound=Command | Callback)
Predicate = Callable[[Context[Any]], Any]


class Check:
    """A decorator that adds a check to a command. ``predicate`` runs the check directly."""

    def __init__(self, predicate: Predicate) -> None:
        self._check = predicate

    async def predicate(self, ctx: Context[Any]) -> bool:
        return bool(await maybe_await(self._check(ctx)))

    def __call__(self, target: TargetT) -> TargetT:
        if isinstance(target, Command):
            target.checks.append(self._check)
        else:
            target.__dict__.setdefault("__commands_checks__", []).append(self._check)
        return target


def check(predicate: Predicate) -> Check:
    """Run the command only if ``predicate(ctx)`` is true. It can be a coroutine function."""
    return Check(predicate)


def check_any(*checks: Check) -> Check:
    """Run the command if one of the checks passes."""
    for item in checks:
        if not isinstance(item, Check):
            raise TypeError(f"{item!r} was not created with check().")

    async def predicate(ctx: Context[Any]) -> bool:
        errors: list[CheckFailure] = []
        for item in checks:
            try:
                if await item.predicate(ctx):
                    return True
            except CheckFailure as error:
                errors.append(error)
        raise CheckAnyFailure(list(checks), errors)

    return check(predicate)


def room_only() -> Check:
    """Refuse the command outside a room."""

    def predicate(ctx: Context[Any]) -> bool:
        _require_room(ctx)
        return True

    return check(predicate)


def dm_only() -> Check:
    """Refuse the command in a room."""

    def predicate(ctx: Context[Any]) -> bool:
        if ctx.room is not None:
            raise PrivateMessageOnly
        return True

    return check(predicate)


def is_owner() -> Check:
    """Allow only the owners of the bot. Set ``owner_id`` or ``owner_ids`` on the bot."""

    async def predicate(ctx: Context[Any]) -> bool:
        if not await ctx.bot.is_owner(ctx.author):
            raise NotOwner("You do not own this bot.")
        return True

    return check(predicate)


def is_nsfw() -> Check:
    """Allow the command only in an age-restricted lane."""

    def predicate(ctx: Context[Any]) -> bool:
        room = _require_room(ctx)
        lane = room.get_lane(ctx._lane_id)
        if lane is None or not lane.is_nsfw():
            raise NSFWLaneRequired(lane or ctx.lane)
        return True

    return check(predicate)


def has_role(item: int | str, /) -> Check:
    """Require that the user has a role, by ID or by exact name."""

    async def predicate(ctx: Context[Any]) -> bool:
        if not (await _author_access(ctx)).has_role(item):
            raise MissingRole(item)
        return True

    return check(predicate)


def has_any_role(*items: int | str) -> Check:
    """Require that the user has one of the roles, by ID or by exact name."""

    async def predicate(ctx: Context[Any]) -> bool:
        access = await _author_access(ctx)
        if not any(access.has_role(item) for item in items):
            raise MissingAnyRole(items)
        return True

    return check(predicate)


def bot_has_role(item: int | str, /) -> Check:
    """Require that the bot has a role, by ID or by exact name."""

    async def predicate(ctx: Context[Any]) -> bool:
        if not (await _bot_access(ctx)).has_role(item):
            raise BotMissingRole(item)
        return True

    return check(predicate)


def bot_has_any_role(*items: int | str) -> Check:
    """Require that the bot has one of the roles, by ID or by exact name."""

    async def predicate(ctx: Context[Any]) -> bool:
        access = await _bot_access(ctx)
        if not any(access.has_role(item) for item in items):
            raise BotMissingAnyRole(items)
        return True

    return check(predicate)


def has_permissions(**perms: bool) -> Check:
    """Require permissions of the user in the lane.

    Veiled shows the lane permissions only to a bot with the ``manage_lanes`` permission. Without it, the
    check raises :exc:`veiled.ClientException` and the command does not run.
    """
    Permissions(**perms)

    async def predicate(ctx: Context[Any]) -> bool:
        granted = await fetch_lane_permissions(ctx, _require_room(ctx), ctx.author.id)
        if missing := missing_permissions(granted, perms):
            raise MissingPermissions(missing)
        return True

    return check(predicate)


def bot_has_permissions(**perms: bool) -> Check:
    """Require permissions of the bot in the lane. The bot needs ``manage_lanes`` for this check."""
    Permissions(**perms)

    async def predicate(ctx: Context[Any]) -> bool:
        granted = await fetch_lane_permissions(ctx, _require_room(ctx), _bot_user(ctx).id)
        if missing := missing_permissions(granted, perms):
            raise BotMissingPermissions(missing)
        return True

    return check(predicate)


def has_room_permissions(**perms: bool) -> Check:
    """Require permissions of the user in the whole room. Lane overwrites do not count."""
    Permissions(**perms)

    async def predicate(ctx: Context[Any]) -> bool:
        if missing := missing_permissions((await _author_access(ctx)).permissions, perms):
            raise MissingPermissions(missing)
        return True

    return check(predicate)


def bot_has_room_permissions(**perms: bool) -> Check:
    """Require permissions of the bot in the whole room. Lane overwrites do not count."""
    Permissions(**perms)

    async def predicate(ctx: Context[Any]) -> bool:
        if missing := missing_permissions((await _bot_access(ctx)).permissions, perms):
            raise BotMissingPermissions(missing)
        return True

    return check(predicate)


def cooldown(
    rate: float, per: float, type: BucketType | Callable[[Context[Any]], Hashable] = BucketType.default
) -> Callable[[TargetT], TargetT]:
    """Allow ``rate`` uses in ``per`` seconds for each bucket."""
    mapping = CooldownMapping.from_cooldown(rate, per, type)
    return _attribute_setter("_cooldowns", "__commands_cooldown__", mapping)


def dynamic_cooldown(
    cooldown: Callable[[Context[Any]], Any], type: BucketType | Callable[[Context[Any]], Hashable]
) -> Callable[[TargetT], TargetT]:
    """Choose the :class:`Cooldown` for each bucket with a function. ``None`` means no cooldown."""
    if isinstance(cooldown, Cooldown) or not callable(cooldown):
        raise TypeError("dynamic_cooldown takes a function that returns a Cooldown.")
    return _attribute_setter("_cooldowns", "__commands_cooldown__", CooldownMapping(cooldown, type))


def max_concurrency(
    number: int, per: BucketType = BucketType.default, *, wait: bool = False
) -> Callable[[TargetT], TargetT]:
    """Limit how many copies of the command run at the same time. ``wait`` queues the others."""
    limit = MaxConcurrency(number, per=per, wait=wait)
    return _attribute_setter("_concurrency", "__commands_max_concurrency__", limit)


def before_invoke(coro: Callback) -> Callable[[TargetT], TargetT]:
    """Run a function before the command."""
    return _hook_setter("before", coro)


def after_invoke(coro: Callback) -> Callable[[TargetT], TargetT]:
    """Run a function after the command."""
    return _hook_setter("after", coro)


def _hook_setter(name: str, coro: Callback) -> Callable[[TargetT], TargetT]:
    require_coroutine(coro, "hook")

    def decorator(target: TargetT) -> TargetT:
        if isinstance(target, Command):
            hooks = target._hooks
        else:
            hooks = target.__dict__.setdefault("__commands_hooks__", InvokeHooks())
        setattr(hooks, name, coro)
        return target

    return decorator


def _attribute_setter(command_name: str, function_name: str, value: Any) -> Callable[[TargetT], TargetT]:
    def decorator(target: TargetT) -> TargetT:
        setattr(target, command_name if isinstance(target, Command) else function_name, value.copy())
        return target

    return decorator


def _require_room(ctx: Context[Any]) -> Room:
    if ctx.room is None:
        raise NoPrivateMessage
    return ctx.room


def _bot_user(ctx: Context[Any]) -> User:
    if ctx.me is None:
        raise ClientException("The bot is not logged in.")
    return ctx.me


async def _author_access(ctx: Context[Any]) -> MemberAccess:
    return await fetch_member_access(ctx, _require_room(ctx), ctx.author.id)


async def _bot_access(ctx: Context[Any]) -> MemberAccess:
    return await fetch_member_access(ctx, _require_room(ctx), _bot_user(ctx).id)
