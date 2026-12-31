from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine, Iterable
from typing import Any, TypeAlias

_log = logging.getLogger(__name__)

Handler: TypeAlias = Callable[..., Coroutine[Any, Any, object]]
Check: TypeAlias = Callable[..., bool]
ErrorHandler: TypeAlias = Callable[..., Coroutine[Any, Any, None]]


class EventDispatcher:
    """Runs event handlers as tasks and resolves ``wait_for`` calls."""

    def __init__(self, on_error: ErrorHandler) -> None:
        self._on_error = on_error
        self._waiters: dict[str, list[tuple[asyncio.Future[Any], Check | None]]] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    def dispatch(self, name: str, handlers: Iterable[Handler], *args: object) -> list[asyncio.Task[None]]:
        self._resolve_waiters(name, args)
        return [self._start(name, handler, args) for handler in handlers]

    def _start(self, name: str, handler: Handler, args: tuple[object, ...]) -> asyncio.Task[None]:
        task = asyncio.create_task(self._run(name, handler, args), name=f"veiled: on_{name}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def wait_for(self, name: str, check: Check | None, timeout: float | None) -> Coroutine[Any, Any, Any]:
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        waiter = (future, check)
        waiters = self._waiters.setdefault(name, [])
        waiters.append(waiter)
        future.add_done_callback(lambda _: waiters.remove(waiter))
        return asyncio.wait_for(future, timeout)

    async def _run(self, name: str, handler: Handler, args: tuple[object, ...]) -> None:
        try:
            await handler(*args)
        except Exception:
            try:
                await self._on_error(f"on_{name}", *args)
            except Exception:
                _log.exception("on_error failed for on_%s.", name)

    def _resolve_waiters(self, name: str, args: tuple[object, ...]) -> None:
        for future, check in tuple(self._waiters.get(name, ())):
            if future.done():
                continue
            try:
                if check is None or check(*args):
                    future.set_result(args[0] if len(args) == 1 else args or None)
            except Exception as error:
                future.set_exception(error)
