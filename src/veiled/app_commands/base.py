from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, TypeVar

from ..callables import Callback, call_bound, maybe_await, require_coroutine
from ..errors import UnsupportedFeature
from ..permissions import Permissions
from .errors import AppCommandError, CommandInvokeError

if TYPE_CHECKING:
    from ..interactions import Interaction
    from .commands import Command
    from .context_menu import ContextMenu

Check = Callable[..., Any]
CallbackT = TypeVar("CallbackT", bound=Callback)


class Invokable:
    """What slash commands and context menus have in common: a callback, checks and an error handler."""

    name: str
    callback: Callback
    checks: list[Check]
    on_error: Callback | None
    binding: Any = None

    def _open(self, callback: Callback, extras: dict[Any, Any] | None) -> None:
        require_coroutine(callback, "callback of an application command")
        self.callback = callback
        self.checks = list(getattr(callback, "__app_command_checks__", ()))
        self.on_error = None
        self.extras = extras or {}
        self.module: str | None = callback.__module__
        self.default_permissions: Permissions | None = getattr(callback, "__app_command_permissions__", None)
        self._room_ids: list[int] | None = getattr(callback, "__app_command_rooms__", None)

    def add_check(self, func: Check, /) -> None:
        """Add a check."""
        self.checks.append(func)

    def remove_check(self, func: Check, /) -> None:
        """Remove a check. An unknown check has no effect."""
        if func in self.checks:
            self.checks.remove(func)

    def error(self, coro: CallbackT) -> CallbackT:
        """Register the error handler. It receives the interaction and the error."""
        require_coroutine(coro, "error handler")
        self.on_error = coro
        return coro

    async def _run_checks(self, interaction: Interaction[Any]) -> bool:
        for check in self.checks:
            if not await maybe_await(check(interaction)):
                return False
        return True

    async def _run_callback(self, command: Command | ContextMenu, *args: Any, **options: Any) -> None:
        try:
            await self.callback(*args, **options)
        except AppCommandError:
            raise
        except Exception as error:
            raise CommandInvokeError(command, error) from error

    async def _run_error_handler(self, interaction: Interaction[Any], error: AppCommandError) -> None:
        if self.on_error is not None:
            await call_bound(self.on_error, self.binding, interaction, error)


def refuse_nsfw(nsfw: bool) -> None:
    if nsfw:
        raise UnsupportedFeature(
            "Veiled does not enforce nsfw on application commands. Check interaction.lane in the command."
        )


def permission_text(permissions: Permissions | None) -> str | None:
    return None if permissions is None else str(permissions.value)


def room_ids(rooms: Sequence[Any]) -> list[int]:
    return [room if isinstance(room, int) else room.id for room in rooms]
