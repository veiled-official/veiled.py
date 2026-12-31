from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any, Self

from .arguments import ArgumentParser
from .context import Context
from .core import Command, create_command
from .errors import CommandRegistrationError
from .hooks import Callback

__all__ = ("Group", "GroupMixin", "group")


class CommandTable(dict[str, Command]):
    """Commands by name and alias."""

    def __init__(self, *, case_insensitive: bool) -> None:
        super().__init__()
        self.case_insensitive = case_insensitive

    def key(self, name: str) -> str:
        return name.casefold() if self.case_insensitive else name

    def find(self, name: str) -> Command | None:
        return self.get(self.key(name))


class GroupMixin:
    """Holds commands. :class:`Bot` and :class:`Group` use it."""

    all_commands: CommandTable
    case_insensitive: bool

    def _open_table(self, case_insensitive: bool) -> None:
        self.case_insensitive = case_insensitive
        self.all_commands = CommandTable(case_insensitive=case_insensitive)

    def _parent(self) -> Group | None:
        return None

    @property
    def commands(self) -> set[Command]:
        """The commands, without the commands of subgroups."""
        return set(self.all_commands.values())

    def add_command(self, command: Command, /) -> None:
        """Add a command. A name that is in use raises :exc:`CommandRegistrationError`."""
        if not isinstance(command, Command):
            raise TypeError(f"Pass a Command, not {type(command).__name__}.")
        names = [self.all_commands.key(name) for name in (command.name, *command.aliases)]
        for name in names:
            if name in self.all_commands:
                raise CommandRegistrationError(name, alias_conflict=name != names[0])
        command.parent = self._parent()
        self.all_commands.update(dict.fromkeys(names, command))

    def remove_command(self, name: str, /) -> Command | None:
        """Remove a command and return it. The name of an alias removes only the alias."""
        key = self.all_commands.key(name)
        command = self.all_commands.pop(key, None)
        if command is not None and self.all_commands.key(command.name) == key:
            for alias in command.aliases:
                if self.all_commands.find(alias) is command:
                    del self.all_commands[self.all_commands.key(alias)]
        return command

    def walk_commands(self) -> Iterator[Command]:
        """Iterate over every command, including the commands of subgroups."""
        for command in tuple(dict.fromkeys(self.all_commands.values())):
            yield command
            if isinstance(command, Group):
                yield from command.walk_commands()

    def get_command(self, name: str, /) -> Command | None:
        """Return a command by its full name, such as ``tag add``."""
        names = name.split()
        if not names:
            return None
        command = self.all_commands.find(names[0])
        for part in names[1:]:
            command = command.all_commands.find(part) if isinstance(command, Group) else None
        return command

    def command(
        self, name: str | None = None, cls: type[Command] = Command, **options: Any
    ) -> Callable[[Callback], Command]:
        """Create a command and add it."""

        def decorator(function: Callback) -> Command:
            created = create_command(cls, function, name, options)
            self.add_command(created)
            return created

        return decorator

    def group(
        self, name: str | None = None, cls: type[Group] | None = None, **options: Any
    ) -> Callable[[Callback], Group]:
        """Create a group and add it."""

        def decorator(function: Callback) -> Group:
            created = create_command(cls or Group, function, name, options)
            self.add_command(created)
            return created

        return decorator


class Group(GroupMixin, Command):
    """A command with subcommands.

    With ``invoke_without_command`` the callback runs only if the user names no subcommand.
    """

    def __init__(
        self,
        callback: Callback,
        *,
        invoke_without_command: bool = False,
        case_insensitive: bool = False,
        **options: Any,
    ) -> None:
        self.invoke_without_command = invoke_without_command
        self._open_table(case_insensitive)
        super().__init__(callback, **options)

    def _parent(self) -> Group:
        return self

    def _copy(self, defaults: dict[str, Any], copies: dict[Command, Command]) -> Self:
        clone = super()._copy(defaults, copies)
        for command in self.commands:
            clone.add_command(command._copy(defaults, copies))
        return clone

    async def invoke(self, ctx: Context[Any], /) -> None:
        """Run the callback, the named subcommand, or both."""
        ctx.invoked_subcommand = None
        ctx.subcommand_passed = None
        early = not self.invoke_without_command
        if early:
            await self._prepare(ctx)
        start = ctx.view.index
        subcommand = self._read_subcommand(ctx)
        if early:
            await self._run_callback(ctx)
        ctx.invoked_parents.append(ctx.invoked_with or "")
        if subcommand is not None:
            ctx.invoked_with = ctx.subcommand_passed
            await subcommand.invoke(ctx)
        elif not early:
            ctx.view.index = ctx.view.previous = start
            passed = ctx.subcommand_passed
            await self._prepare(ctx)
            ctx.subcommand_passed = passed
            await self._run_callback(ctx)

    async def reinvoke(self, ctx: Context[Any], /, *, call_hooks: bool = False) -> None:
        """Call the group again without checks and cooldowns."""
        ctx.invoked_subcommand = None
        ctx.subcommand_passed = None
        early = not self.invoke_without_command
        if early:
            ctx.command = self
            await ArgumentParser(ctx, self).parse()
        start = ctx.view.index
        subcommand = self._read_subcommand(ctx)
        if early:
            await self._call_again(ctx, call_hooks)
        ctx.invoked_parents.append(ctx.invoked_with or "")
        if subcommand is not None:
            ctx.invoked_with = ctx.subcommand_passed
            await subcommand.reinvoke(ctx, call_hooks=call_hooks)
        elif not early:
            ctx.view.index = ctx.view.previous = start
            await super().reinvoke(ctx, call_hooks=call_hooks)

    def _read_subcommand(self, ctx: Context[Any]) -> Command | None:
        ctx.view.skip_ws()
        word = ctx.view.get_word()
        ctx.subcommand_passed = word or None
        ctx.invoked_subcommand = self.all_commands.find(word) if word else None
        return ctx.invoked_subcommand


def group(name: str | None = None, cls: type[Group] = Group, **options: Any) -> Callable[[Callback], Group]:
    """Turn a coroutine function into a :class:`Group`."""

    def decorator(function: Callback) -> Group:
        return create_command(cls, function, name, options)

    return decorator
