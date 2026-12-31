from __future__ import annotations

import inspect
import logging
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any, ClassVar, Self, TypeVar

from .core import Command
from .groups import Group
from .hooks import maybe_await, require_coroutine

if TYPE_CHECKING:
    from .bot import Bot
    from .context import Context
    from .errors import CommandError

__all__ = ("Cog",)

_log = logging.getLogger(__name__)

ListenerT = TypeVar("ListenerT", bound=Callable[..., Any])


class Cog:
    """A class that groups commands, listeners and state.

    Class options: ``name``, ``description`` and ``command_attrs``, which sets default options for every
    command of the cog.
    """

    __cog_name__: ClassVar[str]
    __cog_description__: ClassVar[str]
    __cog_command_attrs__: ClassVar[dict[str, Any]] = {}
    __cog_commands__: list[Command]

    def __init_subclass__(
        cls,
        *,
        name: str | None = None,
        description: str | None = None,
        command_attrs: dict[str, Any] | None = None,
    ) -> None:
        super().__init_subclass__()
        cls.__cog_name__ = cls.__name__ if name is None else name
        cls.__cog_description__ = inspect.cleandoc(cls.__doc__ or "") if description is None else description
        if command_attrs is not None:
            cls.__cog_command_attrs__ = command_attrs
        for attribute, value in vars(cls).items():
            reserved = attribute.startswith(("cog_", "bot_"))
            if reserved and (isinstance(value, Command) or hasattr(value, "__cog_listener_names__")):
                raise TypeError(
                    f"{cls.__name__}.{attribute}: a command or listener cannot start with cog_ or bot_."
                )

    def __new__(cls, *args: Any, **kwargs: Any) -> Self:
        self = super().__new__(cls)
        members = {name: getattr(cls, name) for base in reversed(cls.__mro__) for name in vars(base)}
        found = {name: value for name, value in members.items() if isinstance(value, Command)}
        copies: dict[Command, Command] = {}
        self.__cog_commands__ = [
            command._copy(cls.__cog_command_attrs__, copies)
            for command in dict.fromkeys(found.values())
            if command.parent is None
        ]
        for command in copies.values():
            command.cog = self
        for name, original in found.items():
            if original in copies:
                setattr(self, name, copies[original])
        return self

    @property
    def qualified_name(self) -> str:
        """The name of the cog."""
        return self.__cog_name__

    @property
    def description(self) -> str:
        """The description for the help command."""
        return self.__cog_description__

    def get_commands(self) -> list[Command]:
        """Return the commands, without the commands of groups."""
        return list(self.__cog_commands__)

    def walk_commands(self) -> Iterator[Command]:
        """Iterate over every command, including the commands of groups."""
        for command in self.__cog_commands__:
            yield command
            if isinstance(command, Group):
                yield from command.walk_commands()

    def get_listeners(self) -> list[tuple[str, Callable[..., Any]]]:
        """Return the event names and functions of the listeners."""
        listeners = []
        for attribute in dir(type(self)):
            function = getattr(type(self), attribute, None)
            for event in getattr(function, "__cog_listener_names__", ()):
                listeners.append((event, getattr(self, attribute)))
        return listeners

    @classmethod
    def listener(cls, name: str | None = None) -> Callable[[ListenerT], ListenerT]:
        """Mark a method as a listener for an event such as ``on_message``."""
        if name is not None and not isinstance(name, str):
            raise TypeError("Use @Cog.listener() with parentheses.")

        def decorator(function: ListenerT) -> ListenerT:
            require_coroutine(function, "listener")
            names = vars(function).setdefault("__cog_listener_names__", [])
            names.append(name or function.__name__)
            return function

        return decorator

    def has_error_handler(self) -> bool:
        """Return whether the cog overrides :meth:`cog_command_error`."""
        return self._overrides("cog_command_error")

    async def cog_load(self) -> None:
        """Run when the bot adds the cog. An exception stops the load."""

    async def cog_unload(self) -> None:
        """Run after the bot removed the cog."""

    def bot_check_once(self, ctx: Context[Any]) -> Any:
        """Check every message with a command of the bot once."""
        return True

    def bot_check(self, ctx: Context[Any]) -> Any:
        """Check every command of the bot."""
        return True

    def cog_check(self, ctx: Context[Any]) -> Any:
        """Check every command of the cog."""
        return True

    async def cog_command_error(self, ctx: Context[Any], error: CommandError) -> None:
        """Handle an error of a command of the cog."""

    async def cog_before_invoke(self, ctx: Context[Any]) -> None:
        """Run before every command of the cog."""

    async def cog_after_invoke(self, ctx: Context[Any]) -> None:
        """Run after every command of the cog."""

    def _overrides(self, name: str) -> bool:
        return getattr(type(self), name) is not getattr(Cog, name)

    async def _attach(self, bot: Bot) -> None:
        await maybe_await(self.cog_load())
        try:
            for command in self.__cog_commands__:
                bot.add_command(command)
            for event, function in self.get_listeners():
                bot.add_listener(function, event)
        except BaseException:
            self._detach(bot)
            raise
        if self._overrides("bot_check"):
            bot.add_check(self.bot_check)
        if self._overrides("bot_check_once"):
            bot.add_check(self.bot_check_once, call_once=True)

    def _detach(self, bot: Bot) -> None:
        for command in self.__cog_commands__:
            if bot.get_command(command.name) is command:
                bot.remove_command(command.name)
        for event, function in self.get_listeners():
            bot.remove_listener(function, event)
        bot.remove_check(self.bot_check)
        bot.remove_check(self.bot_check_once, call_once=True)

    async def _unload(self) -> None:
        try:
            await maybe_await(self.cog_unload())
        except Exception:
            _log.exception("cog_unload of %s failed.", self.qualified_name)
