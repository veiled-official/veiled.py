from __future__ import annotations

import itertools
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any

from ...errors import UnsupportedFeature
from ...mentions import AllowedMentions
from .cog import Cog
from .core import Command
from .groups import Group
from .help import HelpCommand, Mapped
from .paginator import Paginator

if TYPE_CHECKING:
    from .context import Context

__all__ = ("DefaultHelpCommand", "MinimalHelpCommand")


class _PagedHelpCommand(HelpCommand):
    paginator: Paginator
    no_category: str

    def __init__(
        self, *, sort_commands: bool, dm_help: bool | None, no_category: str, **options: Any
    ) -> None:
        if dm_help is not False:
            raise UnsupportedFeature("This version of veiled.py cannot send the help as a direct message.")
        super().__init__(**options)
        self.sort_commands = sort_commands
        self.dm_help = dm_help
        self.no_category = no_category

    async def send_pages(self) -> None:
        """Send every page."""
        for page in self.paginator.pages:
            await self.get_destination().send(page, allowed_mentions=AllowedMentions.none())

    async def prepare_help_command(self, ctx: Context[Any], command: str | None = None, /) -> None:
        self.paginator.clear()

    def _in_order(self, commands: Iterable[Command]) -> list[Command]:
        return sorted(commands, key=lambda command: command.name) if self.sort_commands else list(commands)

    async def _grouped_commands(self) -> list[tuple[str, list[Command]]]:
        def category(command: Command) -> str:
            return command.cog_name or self.no_category

        found = await self.filter_commands(self.context.bot.commands, sort=True, key=category)
        return [(name, self._in_order(items)) for name, items in itertools.groupby(found, key=category)]


class DefaultHelpCommand(_PagedHelpCommand):
    """The help command of a new :class:`Bot`. It sends code blocks."""

    def __init__(
        self,
        *,
        width: int = 80,
        indent: int = 2,
        sort_commands: bool = True,
        dm_help: bool | None = False,
        arguments_heading: str = "Arguments:",
        commands_heading: str = "Commands:",
        default_argument_description: str = "No description given",
        no_category: str = "No Category",
        show_parameter_descriptions: bool = True,
        paginator: Paginator | None = None,
        **options: Any,
    ) -> None:
        super().__init__(sort_commands=sort_commands, dm_help=dm_help, no_category=no_category, **options)
        self.width = width
        self.indent = indent
        self.arguments_heading = arguments_heading
        self.commands_heading = commands_heading
        self.default_argument_description = default_argument_description
        self.show_parameter_descriptions = show_parameter_descriptions
        self.paginator = paginator or Paginator()

    def shorten_text(self, text: str, /) -> str:
        """Cut a text to ``width``."""
        return text if len(text) <= self.width else f"{text[: self.width - 3].rstrip()}..."

    def get_ending_note(self) -> str:
        """Return the last text of the help."""
        name = f"{self.context.clean_prefix}{self.invoked_with}"
        return (
            f"Type {name} command for more info on a command.\n"
            f"You can also type {name} category for more info on a category."
        )

    def add_indented_commands(
        self, commands: Sequence[Command], /, *, heading: str, max_size: int | None = None
    ) -> None:
        """Add a list of commands with their short texts."""
        if not commands:
            return
        self.paginator.add_line(heading)
        size = max_size or self.get_max_size(commands)
        for command in commands:
            entry = f"{' ' * self.indent}{command.name:<{size}} {command.short_doc}".rstrip()
            self.paginator.add_line(self.shorten_text(entry))

    def add_command_arguments(self, command: Command, /) -> None:
        """Add the parameters of a command."""
        params = command.clean_params.values()
        if not params:
            return
        self.paginator.add_line(self.arguments_heading)
        size = max(len(param.displayed_name or param.name) for param in params)
        for param in params:
            name = param.displayed_name or param.name
            text = param.description or self.default_argument_description
            entry = f"{' ' * self.indent}{name:<{size}} {text}"
            shown = param.displayed_default
            if shown is not None:
                entry += f" (default: {shown})"
            self.paginator.add_line(self.shorten_text(entry))

    def add_command_formatting(self, command: Command, /) -> None:
        """Add the texts of a command."""
        if command.description:
            self.paginator.add_line(command.description, empty=True)
        self.paginator.add_line(self.get_command_signature(command), empty=True)
        for line in (command.help or "").splitlines():
            self.paginator.add_line(line)
        if command.help:
            self.paginator.add_line()

    async def send_bot_help(self, mapping: Mapped, /) -> None:
        if self.context.bot.description:
            self.paginator.add_line(self.context.bot.description, empty=True)
        groups = await self._grouped_commands()
        size = max((self.get_max_size(commands) for _, commands in groups), default=0)
        for name, commands in groups:
            self.add_indented_commands(commands, heading=f"\u200b{name}:", max_size=size)
        self._add_note()
        await self.send_pages()

    async def send_command_help(self, command: Command, /) -> None:
        self.add_command_formatting(command)
        if self.show_parameter_descriptions:
            self.add_command_arguments(command)
        await self.send_pages()

    async def send_group_help(self, group: Group, /) -> None:
        self.add_command_formatting(group)
        if self.show_parameter_descriptions:
            self.add_command_arguments(group)
        await self._send_list(group.commands)

    async def send_cog_help(self, cog: Cog, /) -> None:
        if cog.description:
            self.paginator.add_line(cog.description, empty=True)
        await self._send_list(cog.get_commands())

    async def _send_list(self, commands: Iterable[Command]) -> None:
        found = await self.filter_commands(commands, sort=self.sort_commands)
        self.add_indented_commands(found, heading=self.commands_heading)
        if found:
            self._add_note()
        await self.send_pages()

    def _add_note(self) -> None:
        note = self.get_ending_note()
        if note:
            self.paginator.add_line()
            for line in note.splitlines():
                self.paginator.add_line(line)


class MinimalHelpCommand(_PagedHelpCommand):
    """A help command that sends normal text."""

    def __init__(
        self,
        *,
        sort_commands: bool = True,
        dm_help: bool | None = False,
        commands_heading: str = "Commands",
        aliases_heading: str = "Aliases:",
        no_category: str = "No Category",
        paginator: Paginator | None = None,
        **options: Any,
    ) -> None:
        super().__init__(sort_commands=sort_commands, dm_help=dm_help, no_category=no_category, **options)
        self.commands_heading = commands_heading
        self.aliases_heading = aliases_heading
        self.paginator = paginator or Paginator(prefix=None, suffix=None)

    def get_opening_note(self) -> str | None:
        """Return the first text of the help."""
        name = f"{self.context.clean_prefix}{self.invoked_with}"
        return (
            f"Use `{name} [command]` for more info on a command.\n"
            f"You can also use `{name} [category]` for more info on a category."
        )

    def get_ending_note(self) -> str | None:
        """Return the last text of the help."""
        return None

    def get_command_signature(self, command: Command, /) -> str:
        """Return the prefix, the name and the parameters of a command."""
        return f"{self.context.clean_prefix}{command.qualified_name} {command.signature}".rstrip()

    def add_bot_commands_formatting(self, commands: Sequence[Command], heading: str, /) -> None:
        """Add the command names of a category."""
        if commands:
            self.paginator.add_line(f"__**{heading}**__")
            self.paginator.add_line("\u2002".join(command.name for command in commands))

    def add_subcommand_formatting(self, command: Command, /) -> None:
        """Add one command of a group or cog."""
        text = f"{self.context.clean_prefix}{command.qualified_name}"
        self.paginator.add_line(f"{text} \N{EN DASH} {command.short_doc}" if command.short_doc else text)

    def add_aliases_formatting(self, aliases: Sequence[str], /) -> None:
        """Add the aliases of a command."""
        self.paginator.add_line(f"**{self.aliases_heading}** {', '.join(aliases)}", empty=True)

    def add_command_formatting(self, command: Command, /) -> None:
        """Add the texts of a command."""
        if command.description:
            self.paginator.add_line(command.description, empty=True)
        self.paginator.add_line(self.get_command_signature(command), empty=not command.aliases)
        if command.aliases:
            self.add_aliases_formatting(command.aliases)
        for line in (command.help or "").splitlines():
            self.paginator.add_line(line)
        if command.help:
            self.paginator.add_line()

    async def send_bot_help(self, mapping: Mapped, /) -> None:
        self._add_note(self.context.bot.description)
        self._add_note(self.get_opening_note())
        for name, commands in await self._grouped_commands():
            self.add_bot_commands_formatting(commands, name)
        self._add_ending()
        await self.send_pages()

    async def send_cog_help(self, cog: Cog, /) -> None:
        self._add_note(self.context.bot.description)
        self._add_note(self.get_opening_note())
        self._add_note(cog.description)
        await self._send_list(cog.get_commands(), f"{cog.qualified_name} {self.commands_heading}")

    async def send_group_help(self, group: Group, /) -> None:
        self.add_command_formatting(group)
        await self._send_list(group.commands, self.commands_heading)

    async def send_command_help(self, command: Command, /) -> None:
        self.add_command_formatting(command)
        self._add_ending()
        await self.send_pages()

    async def _send_list(self, commands: Iterable[Command], heading: str) -> None:
        found = await self.filter_commands(commands, sort=self.sort_commands)
        if found:
            self.paginator.add_line(f"**{heading}**")
            for command in found:
                self.add_subcommand_formatting(command)
        self._add_ending()
        await self.send_pages()

    def _add_note(self, note: str | None) -> None:
        if note:
            self.paginator.add_line(note, empty=True)

    def _add_ending(self) -> None:
        note = self.get_ending_note()
        if note:
            self.paginator.add_line()
            self.paginator.add_line(note)
