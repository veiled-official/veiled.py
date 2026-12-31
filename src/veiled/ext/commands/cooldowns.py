from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable, Hashable
from enum import Enum
from typing import TYPE_CHECKING, Any, TypeAlias

from .errors import CommandOnCooldown, MaxConcurrencyReached

if TYPE_CHECKING:
    from .context import Context

__all__ = ("BucketType", "Cooldown", "CooldownMapping", "MaxConcurrency")


class BucketType(Enum):
    """Who shares a cooldown or a concurrency limit."""

    default = 0
    user = 1
    room = 2
    lane = 3
    member = 4
    category = 5

    def get_key(self, ctx: Context[Any]) -> Hashable:
        """Return the key of the bucket for a context."""
        room = ctx.room or ctx.author
        lane = ctx.lane
        category = getattr(lane, "category", None)
        keys: dict[BucketType, Hashable] = {
            BucketType.default: None,
            BucketType.user: ctx.author.id,
            BucketType.room: room.id,
            BucketType.lane: lane._thread_id or lane._lane_id,
            BucketType.member: (room.id, ctx.author.id),
            BucketType.category: category.id if category else lane._lane_id,
        }
        return keys[self]

    def __call__(self, ctx: Context[Any]) -> Hashable:
        return self.get_key(ctx)


BucketKey: TypeAlias = Callable[..., Hashable]
CooldownFactory: TypeAlias = Callable[..., Any]


class Cooldown:
    """Allows ``rate`` uses in ``per`` seconds."""

    def __init__(self, rate: float, per: float) -> None:
        self.rate = int(rate)
        self.per = float(per)
        if self.rate < 1 or self.per <= 0:
            raise ValueError("A cooldown needs a rate of at least 1 and a time above 0.")
        self._started = 0.0
        self._used = 0

    def get_tokens(self, current: float) -> int:
        """Return how many uses are left."""
        return self.rate if self.is_expired(current) else self.rate - self._used

    def get_retry_after(self, current: float) -> float:
        """Return the seconds until the next use, or 0."""
        return 0.0 if self.get_tokens(current) > 0 else self._started + self.per - current

    def update_rate_limit(self, current: float) -> float | None:
        """Use the cooldown once. Return the seconds to wait if no use is left."""
        if self.is_expired(current):
            self._started = current
            self._used = 0
        if self._used >= self.rate:
            return self.get_retry_after(current)
        self._used += 1
        return None

    def is_expired(self, current: float) -> bool:
        """Return whether the time of the last uses is over."""
        return self._used == 0 or current >= self._started + self.per

    def reset(self) -> None:
        """Give every use back."""
        self._used = 0

    def copy(self) -> Cooldown:
        """Return an unused cooldown with the same limits."""
        return Cooldown(self.rate, self.per)

    def __repr__(self) -> str:
        return f"<Cooldown rate={self.rate} per={self.per}>"


class CooldownMapping:
    """Holds one :class:`Cooldown` for each bucket."""

    def __init__(
        self, factory: CooldownFactory, type: BucketKey, *, original: Cooldown | None = None
    ) -> None:
        self.type = type
        self.original = original
        self._factory = factory
        self._buckets: dict[Hashable, Cooldown] = {}

    @classmethod
    def from_cooldown(cls, rate: float, per: float, type: BucketKey) -> CooldownMapping:
        """Create a mapping whose buckets all have the same limits."""
        original = Cooldown(rate, per)
        return cls(lambda ctx: original.copy(), type, original=original)

    def copy(self) -> CooldownMapping:
        """Return a mapping without buckets."""
        return CooldownMapping(self._factory, self.type, original=self.original)

    def find(self, ctx: Context[Any]) -> Cooldown | None:
        """Return the bucket of a context if it exists."""
        return self._buckets.get(self.type(ctx))

    async def check(self, ctx: Context[Any]) -> None:
        """Use the cooldown of a context once. Raise :exc:`CommandOnCooldown` if no use is left."""
        current = invoked_at(ctx)
        self._buckets = {key: item for key, item in self._buckets.items() if not item.is_expired(current)}
        key = self.type(ctx)
        bucket = self._buckets.get(key)
        if bucket is None:
            created = self._factory(ctx)
            bucket = await created if inspect.isawaitable(created) else created
            if bucket is None:
                return
            bucket = self._buckets.setdefault(key, bucket)
        retry_after = bucket.update_rate_limit(current)
        if retry_after is not None:
            raise CommandOnCooldown(bucket, retry_after, self.type)  # type: ignore[arg-type]


class MaxConcurrency:
    """Limits how many copies of a command run at the same time in one bucket."""

    def __init__(self, number: int, *, per: BucketType, wait: bool) -> None:
        if number < 1:
            raise ValueError("max_concurrency needs a number of at least 1.")
        if not isinstance(per, BucketType):
            raise TypeError(f"per must be a BucketType, not {type(per).__name__}.")
        self.number = number
        self.per = per
        self.wait = wait
        self._running: dict[Hashable, tuple[asyncio.Semaphore, int]] = {}

    def copy(self) -> MaxConcurrency:
        """Return an unused limit."""
        return MaxConcurrency(self.number, per=self.per, wait=self.wait)

    async def acquire(self, ctx: Context[Any]) -> None:
        """Take one place. Raise :exc:`MaxConcurrencyReached` or wait if none is free."""
        key = self.per.get_key(ctx)
        slots, users = self._running.get(key) or (asyncio.Semaphore(self.number), 0)
        if slots.locked() and not self.wait:
            raise MaxConcurrencyReached(self.number, self.per)
        self._running[key] = (slots, users + 1)
        try:
            await slots.acquire()
        except asyncio.CancelledError:
            self._leave(key)
            raise

    def release(self, ctx: Context[Any]) -> None:
        """Free the place."""
        key = self.per.get_key(ctx)
        self._running[key][0].release()
        self._leave(key)

    def _leave(self, key: Hashable) -> None:
        slots, users = self._running[key]
        if users == 1:
            del self._running[key]
        else:
            self._running[key] = (slots, users - 1)


def invoked_at(ctx: Context[Any]) -> float:
    return ctx.message.created_at.timestamp()
