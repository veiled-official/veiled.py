from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Self

from ...errors import VeiledException
from ...mentions import AllowedMentions
from ...messageable import Messageable
from .cog import Cog
from .core import Command
from .errors import CommandError
from .groups import Group

if TYPE_CHECKING:
    from .bot import Bot
    from .context import Context

__all__ = ("HelpCommand",)

_log = logging.getLogger(__name__)

Mapped = Mapping[Cog | None, list[Command]]


class _HelpEntry(Command):
    def __init__(self, helper: HelpCommand, options: dict[str, Any]) -> None:
        async def help(ctx: Context[Any], *, command: str | None = None) -> None:
            await helper._open(ctx).command_callback(ctx, command=command)

        async def on_error(ctx: Context[Any], error: CommandError) -> None:
            await helper._open(ctx).on_help_command_error(ctx, error)

        super().__init__(help, **{"help": "Shows this message", **options})
        self._on_error = on_error
        self.checks.extend(helper._checks)

    def has_error_handler(self) -> bool:
        return False


class HelpCommand:
    """Base class of a help command. Override the ``send_`` methods.

    Each use works on a new instance that is created with the same arguments. ``command_attrs`` sets the
    options of the command, such as ``name`` and ``aliases``.
    """

    def __new__(cls, *args: Any, **options: Any) -> Self:
        self = super().__new__(cls)
        self._arguments = (args, options)
        return self

    _arguments: tuple[tuple[Any, ...], dict[str, Any]]
    context: Context[Any]

    def __init__(
        self,
        *,
        show_hidden: bool = False,
        verify_checks: bool | None = True,
        command_attrs: dict[str, Any] | None = None,
    ) -> None:
        self.show_hidden = show_hidden
        self.verify_checks = verify_checks
        self.command_attrs = command_attrs or {}
        self._cog: Cog | None = None
        self._entry: _HelpEntry | None = None
        self._checks: list[Callable[..., Any]] = []

    @property
    def cog(self) -> Cog | None:
        """The cog that the help command is listed in."""
        return self._cog

    @cog.setter
    def cog(self, value: Cog | None) -> None:
        self._cog = value
        if self._entry is not None:
            self._entry.cog = value

    @property
    def invoked_with(self) -> str | None:
        """The name that started the help command."""
        ctx = self.context
        if self._entry is None or ctx.command is not self._entry:
            return self._entry.name if self._entry else None
        return ctx.invoked_with

    def add_check(self, func: Callable[..., Any], /) -> None:
        """Add a check to the help command."""
        self._checks.append(func)
        if self._entry is not None:
            self._entry.add_check(func)

    def remove_check(self, func: Callable[..., Any], /) -> None:
        """Remove a check from the help command."""
        if func in self._checks:
            self._checks.remove(func)
        if self._entry is not None:
            self._entry.remove_check(func)

    def _add_to(self, bot: Bot) -> None:
        self._entry = _HelpEntry(self, self.command_attrs)
        self._entry.cog = self._cog
        bot.add_command(self._entry)

    def _remove_from(self, bot: Bot) -> None:
        if self._entry is not None:
            bot.remove_command(self._entry.name)
        self._entry = None

    def _open(self, ctx: Context[Any]) -> Self:
        args, options = self._arguments
        opened = type(self)(*args, **options)
        opened._cog, opened._entry, opened._checks = self._cog, self._entry, self._checks
        opened.context = ctx
        return opened

    def get_bot_mapping(self) -> dict[Cog | None, list[Command]]:
        """Return the commands of every cog. The key ``None`` holds the commands without a cog."""
        bot = self.context.bot
        mapping: dict[Cog | None, list[Command]] = {cog: cog.get_commands() for cog in bot.cogs.values()}
        mapping[None] = [command for command in bot.commands if command.cog is None]
        return mapping

    def get_command_signature(self, command: Command, /) -> str:
        """Return the prefix, the names and the parameters of a command."""
        names = command.name if not command.aliases else f"[{'|'.join([command.name, *command.aliases])}]"
        full = f"{command.full_parent_name} {names}".strip()
        return f"{self.context.clean_prefix}{full} {command.signature}".rstrip()

    def remove_mentions(self, string: str, /) -> str:
        """Replace mentions, so that the help command repeats none of them."""
        return re.sub(r"@(everyone|here|[!&]?[0-9]{15,20})", "@\u200b\\1", string)

    def command_not_found(self, string: str, /) -> str:
        """Return the text for an unknown command."""
        return f'No command called "{string}" found.'

    def subcommand_not_found(self, command: Command, string: str, /) -> str:
        """Return the text for an unknown subcommand."""
        if isinstance(command, Group) and command.all_commands:
            return f'Command "{command.qualified_name}" has no subcommand named {string}'
        return f'Command "{command.qualified_name}" has no subcommands.'

    async def filter_commands(
        self,
        commands: Iterable[Command],
        /,
        *,
        sort: bool = False,
        key: Callable[[Command], Any] | None = None,
    ) -> list[Command]:
        """Return the commands that the user can see and run."""
        found = [command for command in commands if self.show_hidden or not command.hidden]
        if sort:
            found.sort(key=key or (lambda command: command.name))
        verify = self.context.room is not None if self.verify_checks is None else self.verify_checks
        if not verify:
            return found
        return [command for command in found if await self._can_run(command)]

    async def _can_run(self, command: Command) -> bool:
        try:
            return await command.can_run(self.context)
        except CommandError:
            return False
        except VeiledException as error:
            _log.warning("The help leaves out %s, because its checks failed: %s", command, error)
            return False

    def get_max_size(self, commands: Sequence[Command], /) -> int:
        """Return the length of the longest command name."""
        return max((len(command.name) for command in commands), default=0)

    def get_destination(self) -> Messageable:
        """Return where the help goes."""
        return self.context

    async def send_error_message(self, error: str, /) -> None:
        """Send the text for an unknown command."""
        await self.get_destination().send(error, allowed_mentions=AllowedMentions.none())

    async def on_help_command_error(self, ctx: Context[Any], error: CommandError, /) -> None:
        """Handle an error of the help command. ``on_command_error`` receives it too."""

    async def send_bot_help(self, mapping: Mapped, /) -> None:
        """Send the help for the whole bot."""

    async def send_cog_help(self, cog: Cog, /) -> None:
        """Send the help for a cog."""

    async def send_group_help(self, group: Group, /) -> None:
        """Send the help for a group."""

    async def send_command_help(self, command: Command, /) -> None:
        """Send the help for a command."""

    async def prepare_help_command(self, ctx: Context[Any], command: str | None = None, /) -> None:
        """Run before the help is built."""

    async def command_callback(self, ctx: Context[Any], /, *, command: str | None = None) -> None:
        """Find what the user asked about and call the fitting ``send_`` method."""
        await self.prepare_help_command(ctx, command)
        if command is None:
            await self.send_bot_help(self.get_bot_mapping())
            return
        cog = ctx.bot.get_cog(command)
        if cog is not None:
            await self.send_cog_help(cog)
            return
        await self._send_named_help(ctx.bot, command.split())

    async def _send_named_help(self, bot: Bot, names: list[str]) -> None:
        found = bot.all_commands.find(names[0]) if names else None
        if found is None:
            await self.send_error_message(self.command_not_found(self.remove_mentions(" ".join(names[:1]))))
            return
        for name in names[1:]:
            child = found.all_commands.find(name) if isinstance(found, Group) else None
            if child is None:
                await self.send_error_message(self.subcommand_not_found(found, self.remove_mentions(name)))
                return
            found = child
        await self._send_command(found)

    async def _send_command(self, command: Command) -> None:
        if isinstance(command, Group):
            await self.send_group_help(command)
        else:
            await self.send_command_help(command)

    async def send_entity(self, entity: Command | Cog | str | None) -> None:
        """Send the help for an object or a name, as :meth:`Context.send_help` does."""
        if entity is None or isinstance(entity, str):
            await self.command_callback(self.context, command=entity)
            return
        await self.prepare_help_command(self.context, entity.qualified_name)
        if isinstance(entity, Cog):
            await self.send_cog_help(entity)
        else:
            await self._send_command(entity)
