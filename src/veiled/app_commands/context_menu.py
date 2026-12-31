from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ..callables import Callback, read_signature
from ..enums import AppCommandType
from ..message import Message
from ..payload import Payload
from ..user import User
from .base import Invokable, permission_text, refuse_nsfw
from .errors import AppCommandError, CheckFailure
from .names import check_menu_name

if TYPE_CHECKING:
    from ..interactions import Interaction

__all__ = ("ContextMenu", "context_menu")


class ContextMenu(Invokable):
    """A command in the menu of a user or a message.

    The annotation of the second parameter, :class:`veiled.User` or :class:`veiled.Message`, chooses the menu.
    """

    def __init__(
        self,
        *,
        name: str,
        callback: Callback,
        type: AppCommandType | None = None,
        nsfw: bool = False,
        extras: dict[Any, Any] | None = None,
    ) -> None:
        refuse_nsfw(nsfw)
        self._open(callback, extras)
        self.name = check_menu_name(name)
        self.type = _read_type(callback)
        if type is not None and type is not self.type:
            raise ValueError(f"The callback is for a {self.type.name} menu, not for a {type.name} menu.")

    @property
    def qualified_name(self) -> str:
        """The name."""
        return self.name

    def to_dict(self) -> Payload:
        """Return the command in the format of the Veiled API."""
        return {
            "type": self.type.value,
            "name": self.name,
            "default_member_permissions": permission_text(self.default_permissions),
        }

    async def _invoke(self, interaction: Interaction[Any], target: Any) -> None:
        if not await self._run_checks(interaction):
            raise CheckFailure(f"The check functions for context menu {self.name!r} failed.")
        await self._run_callback(self, interaction, target)

    async def _handle_error(self, interaction: Interaction[Any], error: AppCommandError) -> None:
        await self._run_error_handler(interaction, error)

    def _handles_errors(self) -> bool:
        return self.on_error is not None

    def __repr__(self) -> str:
        return f"<ContextMenu name={self.name!r} type={self.type.name}>"


def context_menu(
    *, name: str | None = None, nsfw: bool = False, extras: dict[Any, Any] | None = None
) -> Callable[[Callback], ContextMenu]:
    """Turn a coroutine function into a context menu. Add it to a :class:`CommandTree`."""

    def decorator(function: Callback) -> ContextMenu:
        return create_menu(function, name, nsfw=nsfw, extras=extras)

    return decorator


def create_menu(
    function: Callback, name: str | None, *, nsfw: bool, extras: dict[Any, Any] | None
) -> ContextMenu:
    label = function.__name__.replace("_", " ").title() if name is None else name
    return ContextMenu(name=label, callback=function, nsfw=nsfw, extras=extras)


def _read_type(callback: Callback) -> AppCommandType:
    found = [item.annotation for item in read_signature(callback, skip=1, first="interaction")]
    if found == [User]:
        return AppCommandType.user
    if found == [Message]:
        return AppCommandType.message
    raise TypeError(
        "The callback of a context menu takes an interaction and one parameter with the annotation "
        "veiled.User or veiled.Message."
    )
