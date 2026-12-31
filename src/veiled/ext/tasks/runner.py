from __future__ import annotations

import asyncio
import datetime as dt
import inspect
import logging
from collections.abc import Callable, Coroutine, Sequence
from typing import Any, Generic, Self, TypeAlias, TypeVar

import aiohttp

from ...errors import ConnectionClosed, GatewayNotFound, RequestFailed
from ...gateway.backoff import Backoff
from ...utils import MISSING
from .schedule import DailyTimes, Interval, Schedule

__all__ = ("Loop", "loop")

_log = logging.getLogger(__name__)

Function: TypeAlias = Callable[..., Coroutine[Any, Any, Any]]
FunctionT = TypeVar("FunctionT", bound=Function)
HookT = TypeVar("HookT", bound=Function)

RETRIED: tuple[type[BaseException], ...] = (
    OSError,
    TimeoutError,
    aiohttp.ClientError,
    ConnectionClosed,
    GatewayNotFound,
    RequestFailed,
)


class Loop(Generic[FunctionT]):
    """Runs a coroutine function again and again. Create it with :func:`loop`."""

    def __init__(
        self, coro: FunctionT, schedule: Schedule, *, count: int | None, reconnect: bool, name: str | None
    ) -> None:
        if not inspect.iscoroutinefunction(coro):
            raise TypeError(f"A loop needs a coroutine function, not {type(coro).__name__}.")
        if count is not None and count <= 0:
            raise ValueError("count must be greater than 0 or None.")
        self.coro: FunctionT = coro
        self.count = count
        self.reconnect = reconnect
        self._name = name or f"veiled.ext.tasks: {coro.__qualname__}"
        self._schedule = schedule
        self._owner: Any = None
        self._attribute: str | None = None
        self._before: Function | None = None
        self._after: Function | None = None
        self._error: Function | None = None
        self._retried = RETRIED
        self._task: asyncio.Task[None] | None = None
        self._changed = asyncio.Event()
        self._reset()
        self._failed = False

    def _reset(self) -> None:
        self._current_loop = 0
        self._stopping = False
        self._cancelled = False
        self._last: dt.datetime | None = None
        self._next: dt.datetime | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self._attribute = name

    def __get__(self, instance: Any, owner: type) -> Self:
        if instance is None or self._attribute is None:
            return self
        bound = type(self)(
            self.coro, self._schedule, count=self.count, reconnect=self.reconnect, name=self._name
        )
        bound._owner = instance
        bound._before, bound._after, bound._error = self._before, self._after, self._error
        bound._retried = self._retried
        vars(instance)[self._attribute] = bound
        return bound

    @property
    def seconds(self) -> float | None:
        """The seconds between two iterations, or ``None`` for fixed times."""
        return self._schedule.seconds if isinstance(self._schedule, Interval) else None

    @property
    def minutes(self) -> float | None:
        """The minutes between two iterations, or ``None`` for fixed times."""
        return None if self.seconds is None else self.seconds / 60

    @property
    def hours(self) -> float | None:
        """The hours between two iterations, or ``None`` for fixed times."""
        return None if self.seconds is None else self.seconds / 3600

    @property
    def time(self) -> list[dt.time] | None:
        """The fixed times, or ``None`` for an interval."""
        return list(self._schedule.times) if isinstance(self._schedule, DailyTimes) else None

    @property
    def current_loop(self) -> int:
        """The number of finished iterations."""
        return self._current_loop

    @property
    def next_iteration(self) -> dt.datetime | None:
        """The time of the next iteration, or ``None`` if the loop does not run."""
        return self._next

    def get_task(self) -> asyncio.Task[None] | None:
        """Return the task of the loop while it runs."""
        return self._task if self.is_running() else None

    def is_running(self) -> bool:
        """Return whether the loop runs."""
        return self._task is not None and not self._task.done()

    def is_being_cancelled(self) -> bool:
        """Return whether :meth:`cancel` stops the loop now. Use it in ``after_loop``."""
        return self._cancelled

    def failed(self) -> bool:
        """Return whether an exception stopped the loop."""
        return self._failed

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        """Call the function once."""
        return await self.coro(*self._bound(*args), **kwargs)

    def start(self, *args: Any, **kwargs: Any) -> asyncio.Task[None]:
        """Start the loop. It needs a running event loop, so call it in ``setup_hook`` or later."""
        if self.is_running():
            raise RuntimeError("Task is already launched and is not completed.")
        asyncio.get_running_loop()
        self._reset()
        self._failed = False
        self._changed = asyncio.Event()
        self._task = asyncio.create_task(self._run(args, kwargs), name=self._name)
        self._task.add_done_callback(_mark_seen)
        return self._task

    def stop(self) -> None:
        """Stop after the current iteration."""
        if self.is_running():
            self._stopping = True
            self._changed.set()

    def cancel(self) -> None:
        """Stop now, also in the middle of an iteration."""
        if self._task is not None and self.is_running():
            self._cancelled = True
            self._task.cancel()

    def restart(self, *args: Any, **kwargs: Any) -> None:
        """Cancel the loop and start it again when it has stopped."""
        if self._task is None or not self.is_running():
            self.start(*args, **kwargs)
            return
        self._task.add_done_callback(lambda _: self.start(*args, **kwargs))
        self.cancel()

    def add_exception_type(self, *exceptions: type[BaseException]) -> None:
        """Retry an iteration after these exceptions too."""
        for item in exceptions:
            if not isinstance(item, type) or not issubclass(item, BaseException):
                raise TypeError(f"{item!r} is not an exception class.")
        self._retried = (*self._retried, *exceptions)

    def clear_exception_types(self) -> None:
        """Retry after no exception."""
        self._retried = ()

    def remove_exception_type(self, *exceptions: type[BaseException]) -> bool:
        """Do not retry after these exceptions. Return whether all of them were in use."""
        known = all(item in self._retried for item in exceptions)
        self._retried = tuple(item for item in self._retried if item not in exceptions)
        return known

    def before_loop(self, coro: HookT, /) -> HookT:
        """Register a function that runs before the first iteration."""
        self._before = _require_coroutine(coro)
        return coro

    def after_loop(self, coro: HookT, /) -> HookT:
        """Register a function that runs when the loop ends, also after :meth:`cancel`."""
        self._after = _require_coroutine(coro)
        return coro

    def error(self, coro: HookT, /) -> HookT:
        """Register a function that receives the exception that stopped the loop. The default logs it."""
        self._error = _require_coroutine(coro)
        return coro

    def change_interval(
        self,
        *,
        seconds: float = 0,
        minutes: float = 0,
        hours: float = 0,
        time: dt.time | Sequence[dt.time] = MISSING,
    ) -> None:
        """Change when the loop runs. The new time also applies to the current wait."""
        self._schedule = _read_schedule(seconds, minutes, hours, time)
        if self.is_running() and self._last is not None:
            self._next = self._schedule.after(self._last, _now())
            self._changed.set()

    def _bound(self, *args: Any) -> tuple[Any, ...]:
        return args if self._owner is None else (self._owner, *args)

    async def _run(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        try:
            if self._before is not None:
                await self._before(*self._bound())
            await self._iterate(args, kwargs)
        except asyncio.CancelledError:
            self._cancelled = True
            raise
        except Exception as error:
            self._failed = True
            await self._report(error)
            raise
        finally:
            try:
                if self._after is not None:
                    await self._after(*self._bound())
            finally:
                self._reset()

    async def _iterate(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        self._next = self._schedule.first(_now())
        if isinstance(self._schedule, DailyTimes):
            self._last = _now()
        while await self._wait():
            self._last = self._next
            self._next = self._schedule.after(self._last, self._last)
            await self._run_once(args, kwargs)
            self._current_loop += 1
            if self._current_loop == self.count:
                return
            self._next = self._schedule.after(self._last, _now())

    async def _run_once(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        backoff = Backoff()
        while True:
            try:
                await self.coro(*self._bound(*args), **kwargs)
            except self._retried as error:
                if not self.reconnect:
                    raise
                delay = backoff.next_delay()
                _log.warning("%s failed with %r. It runs again in %.2f seconds.", self._name, error, delay)
                await asyncio.sleep(delay)
            else:
                return

    async def _wait(self) -> bool:
        while not self._stopping and self._next is not None:
            delay = (self._next - _now()).total_seconds()
            if delay <= 0:
                await asyncio.sleep(0)
                return not self._stopping
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), delay)
            except TimeoutError:
                continue
        return False

    async def _report(self, error: Exception) -> None:
        if self._error is not None:
            await self._error(*self._bound(error))
        else:
            _log.error("Unhandled exception in %s.", self._name, exc_info=error)


def loop(
    *,
    seconds: float = 0,
    minutes: float = 0,
    hours: float = 0,
    time: dt.time | Sequence[dt.time] = MISSING,
    count: int | None = None,
    reconnect: bool = True,
    name: str | None = None,
) -> Callable[[FunctionT], Loop[FunctionT]]:
    """Run a coroutine function in a loop.

    Pass an interval, or ``time`` with one or more times of the day. After a network error the iteration
    runs again, so a message can be sent twice. ``reconnect=False`` prevents that.
    """
    schedule = _read_schedule(seconds, minutes, hours, time)

    def decorator(function: FunctionT) -> Loop[FunctionT]:
        return Loop(function, schedule, count=count, reconnect=reconnect, name=name)

    return decorator


def _read_schedule(seconds: float, minutes: float, hours: float, times: Any) -> Schedule:
    if times is MISSING:
        return Interval((seconds or 0) + (minutes or 0) * 60 + (hours or 0) * 3600)
    if seconds or minutes or hours:
        raise TypeError("Pass an interval or time, not both.")
    return DailyTimes.read(times)


def _require_coroutine(function: HookT) -> HookT:
    if not inspect.iscoroutinefunction(function):
        raise TypeError(f"Pass a coroutine function, not {type(function).__name__}.")
    return function


def _mark_seen(task: asyncio.Task[None]) -> None:
    if not task.cancelled():
        task.exception()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)
