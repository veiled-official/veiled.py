from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar, overload

from ..callables import require_coroutine
from ..permissions import Permissions
from .base import Invokable, room_ids
from .choice import Choice
from .commands import Command
from .groups import Group

__all__ = (
    "autocomplete",
    "choices",
    "default_permissions",
    "describe",
    "rename",
    "room_only",
    "rooms",
)

T = TypeVar("T")


def describe(**parameters: str) -> Callable[[T], T]:
    """Describe the options of a command: ``@describe(user="Who to greet")``."""
    return _for_options("__app_command_descriptions__", parameters)


def rename(**parameters: str) -> Callable[[T], T]:
    """Give options another name for the users: ``@rename(text="message")``."""
    return _for_options("__app_command_names__", parameters)


def choices(**parameters: list[Choice[Any]]) -> Callable[[T], T]:
    """Give options fixed choices."""
    return _for_options("__app_command_choices__", {name: list(value) for name, value in parameters.items()})


def autocomplete(**parameters: Callable[..., Any]) -> Callable[[T], T]:
    """Give options a function that suggests values."""
    for function in parameters.values():
        require_coroutine(function, "autocomplete function")
    return _for_options("__app_command_autocompletes__", parameters)


def rooms(*room_ids_or_rooms: Any) -> Callable[[T], T]:
    """Register the command only in these rooms. It takes IDs, rooms and :class:`veiled.Object`."""
    ids = room_ids(room_ids_or_rooms)

    def decorator(target: T) -> T:
        _set(target, "_room_ids", "__app_command_rooms__", ids)
        return target

    return decorator


@overload
def room_only(func: None = None) -> Callable[[T], T]: ...


@overload
def room_only(func: T) -> T: ...


def room_only(func: T | None = None) -> T | Callable[[T], T]:
    """Keep the command out of direct messages. Veiled offers every command only in rooms."""
    return (lambda target: target) if func is None else func


def default_permissions(perms_obj: Permissions | None = None, /, **perms: bool) -> Callable[[T], T]:
    """Show the command only to members with these permissions.

    The managers of a room can change this. Use a check if the command must stay protected. Without any
    permission, only administrators see the command.
    """
    permissions = Permissions(**perms) if perms_obj is None else perms_obj

    def decorator(target: T) -> T:
        _set(target, "default_permissions", "__app_command_permissions__", permissions)
        return target

    return decorator


def _set(target: Any, attribute: str, marker: str, value: Any) -> None:
    is_command = isinstance(target, (Invokable, Group))
    setattr(target, attribute if is_command else marker, value)
    if isinstance(target, type) and issubclass(target, Group) and attribute in target.__group_options__:
        target.__group_options__[attribute] = value


def _for_options(marker: str, values: dict[str, Any]) -> Callable[[T], T]:
    def decorator(target: T) -> T:
        if isinstance(target, Command):
            raise TypeError("Put this decorator below the command decorator.")
        stored = target.__dict__.setdefault(marker, {})
        stored.update(values)
        return target

    return decorator
