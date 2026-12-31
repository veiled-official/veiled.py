from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ..enums import AppCommandOptionType, AppCommandType
from ..errors import HTTPException, VeiledException

if TYPE_CHECKING:
    from ..cooldown import Cooldown
    from .commands import Command
    from .context_menu import ContextMenu
    from .transformers import Transformer

__all__ = (
    "AppCommandError",
    "BotMissingPermissions",
    "CheckFailure",
    "CommandAlreadyRegistered",
    "CommandInvokeError",
    "CommandLimitReached",
    "CommandNotFound",
    "CommandOnCooldown",
    "CommandSignatureMismatch",
    "CommandSyncFailure",
    "MissingAnyRole",
    "MissingPermissions",
    "MissingRole",
    "NoPrivateMessage",
    "TransformerError",
)


class AppCommandError(VeiledException):
    """Base class of every error of an application command."""


class CommandInvokeError(AppCommandError):
    """The callback raised an exception. ``original`` holds it."""

    def __init__(self, command: Command | ContextMenu, error: Exception) -> None:
        self.command = command
        self.original = error
        super().__init__(f"Command {command.name!r} raised an exception: {type(error).__name__}: {error}")


class TransformerError(AppCommandError):
    """A transformer could not convert a value. The cause is in ``__cause__``."""

    def __init__(self, value: Any, type: AppCommandOptionType, transformer: Transformer) -> None:
        self.value = value
        self.type = type
        self.transformer = transformer
        super().__init__(f"Failed to convert {value!r} with {transformer!r}")


class CheckFailure(AppCommandError):
    """A check refused the command."""


class NoPrivateMessage(CheckFailure):
    """The command works only in a room."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or "This command cannot be used in direct messages.")


class MissingRole(CheckFailure):
    """The user does not have the role."""

    def __init__(self, missing_role: int | str) -> None:
        self.missing_role = missing_role
        super().__init__(f"Role {missing_role!r} is required to run this command.")


class MissingAnyRole(CheckFailure):
    """The user has none of the roles."""

    def __init__(self, missing_roles: Sequence[int | str]) -> None:
        self.missing_roles = list(missing_roles)
        names = ", ".join(repr(role) for role in missing_roles)
        super().__init__(f"One of these roles is required to run this command: {names}.")


class MissingPermissions(CheckFailure):
    """The user does not have the permissions."""

    _who = "You are"

    def __init__(self, missing_permissions: list[str]) -> None:
        self.missing_permissions = missing_permissions
        names = ", ".join(name.replace("_", " ") for name in missing_permissions)
        super().__init__(f"{self._who} missing these permissions to run this command: {names}.")


class BotMissingPermissions(MissingPermissions):
    """The bot does not have the permissions."""

    _who = "The bot is"


class CommandOnCooldown(CheckFailure):
    """The command has no use left. ``retry_after`` is the wait in seconds."""

    def __init__(self, cooldown: Cooldown, retry_after: float) -> None:
        self.cooldown = cooldown
        self.retry_after = retry_after
        super().__init__(f"You are on cooldown. Try again in {retry_after:.2f}s")


class CommandLimitReached(AppCommandError):
    """The scope has no space for another command."""

    def __init__(
        self, room_id: int | None, limit: int, type: AppCommandType = AppCommandType.chat_input
    ) -> None:
        self.room_id = room_id
        self.limit = limit
        self.type = type
        scope = "global commands" if room_id is None else f"commands of the room {room_id}"
        super().__init__(f"The limit of {limit} {type.name} commands is reached for the {scope}.")


class CommandAlreadyRegistered(AppCommandError):
    """The tree already has a command with this name."""

    def __init__(self, name: str, room_id: int | None) -> None:
        self.name = name
        self.room_id = room_id
        super().__init__(f"Command {name!r} already registered.")


class CommandSignatureMismatch(AppCommandError):
    """The command on Veiled differs from the command in the code. Run :meth:`CommandTree.sync`."""

    def __init__(self, command: Command | ContextMenu) -> None:
        self.command = command
        super().__init__(
            f"The options of command {command.name!r} differ from those on Veiled. Sync the command tree."
        )


class CommandNotFound(AppCommandError):
    """A user started a command that the tree does not have."""

    def __init__(
        self, name: str, parents: list[str], type: AppCommandType = AppCommandType.chat_input
    ) -> None:
        self.name = name
        self.parents = parents
        self.type = type
        super().__init__(f"Application command {' '.join([*parents, name])!r} not found")


class CommandSyncFailure(AppCommandError, HTTPException):
    """Veiled refused the commands, usually because one of them has invalid data."""

    def __init__(self, error: HTTPException) -> None:
        HTTPException.__init__(self, error.status, error.text, code=error.code, retry_after=error.retry_after)
