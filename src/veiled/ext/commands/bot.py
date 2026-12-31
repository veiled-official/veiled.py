from __future__ import annotations

import inspect
import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from types import MappingProxyType, ModuleType
from typing import Any, ClassVar, TypeAlias, TypeVar, overload

from ...app_commands import CommandTree
from ...callables import Callback, maybe_await, require_coroutine
from ...client import Client
from ...errors import ClientException, UnsupportedFeature
from ...events import assert_supported_event
from ...intents import Intents
from ...interactions import Interaction
from ...message import Message
from ...object import Object
from ...user import User
from ...utils import MISSING
from .cog import Cog
from .context import Context
from .core import Command
from .errors import CheckFailure, CommandError, CommandNotFound
from .extensions import ExtensionLoader
from .groups import GroupMixin
from .help import HelpCommand
from .help_pages import DefaultHelpCommand
from .hooks import InvokeHooks
from .hybrid import HybridCommand, HybridGroup, hybrid_command, hybrid_group, slash_command_of
from .view import StringView

__all__ = ("Bot", "when_mentioned", "when_mentioned_or")

_log = logging.getLogger(__name__)

Prefix: TypeAlias = str | Iterable[str] | Callable[..., Any]
CallbackT = TypeVar("CallbackT", bound=Callback)
CheckT = TypeVar("CheckT", bound=Callable[..., Any])
ContextT = TypeVar("ContextT", bound=Context[Any])


def when_mentioned(bot: Bot, msg: Message, /) -> list[str]:
    """Use a mention of the bot as the prefix."""
    return [f"<@{bot.user.id}> ", f"<@!{bot.user.id}> "] if bot.user else []


def when_mentioned_or(*prefixes: str) -> Callable[[Bot, Message], list[str]]:
    """Use a mention of the bot or one of ``prefixes`` as the prefix."""

    def get_prefix(bot: Bot, msg: Message) -> list[str]:
        return [*when_mentioned(bot, msg), *prefixes]

    return get_prefix


class Bot(GroupMixin, Client):
    """A :class:`veiled.Client` with commands.

    Parameters
    ----------
    command_prefix:
        A text, several texts, or a function that receives the bot and the message and returns them.
    help_command:
        The help command. ``None`` removes it.
    description:
        The text above the default help message.
    owner_id, owner_ids:
        The users for :meth:`is_owner`. Veiled does not tell a bot who owns it.
    case_insensitive:
        Whether ``!PING`` starts the command ``ping``. Groups have their own option.
    strip_after_prefix:
        Whether spaces between the prefix and the command are allowed.
    tree_cls:
        The class of :attr:`tree`.
    options:
        The options of :class:`veiled.Client`.
    """

    _extra_events: ClassVar[frozenset[str]] = frozenset({"command", "command_completion", "command_error"})

    def __init__(
        self,
        command_prefix: Prefix,
        *,
        intents: Intents,
        help_command: HelpCommand | None = MISSING,
        description: str | None = None,
        owner_id: int | None = None,
        owner_ids: Collection[int] | None = None,
        case_insensitive: bool = False,
        strip_after_prefix: bool = False,
        tree_cls: type[CommandTree[Any]] = CommandTree,
        **options: Any,
    ) -> None:
        super().__init__(intents=intents, **options)
        if owner_id is not None and owner_ids:
            raise TypeError("Pass owner_id or owner_ids, not both.")
        if owner_ids is not None and (isinstance(owner_ids, str) or not isinstance(owner_ids, Collection)):
            raise TypeError("owner_ids must be a collection of user IDs.")
        self._open_table(case_insensitive)
        self._tree = tree_cls(self)
        self.command_prefix = command_prefix
        self.description = inspect.cleandoc(description) if description else ""
        self.owner_id = owner_id
        self.owner_ids: Collection[int] = owner_ids or set()
        self.strip_after_prefix = strip_after_prefix
        self._cogs: dict[str, Cog] = {}
        self._extensions = ExtensionLoader(self)
        self._listeners: dict[str, list[Callback]] = {}
        self._checks: list[Callable[..., Any]] = []
        self._once_checks: list[Callable[..., Any]] = []
        self._hooks = InvokeHooks()
        self._help_command: HelpCommand | None = None
        self.help_command = DefaultHelpCommand() if help_command is MISSING else help_command

    @property
    def tree(self) -> CommandTree[Any]:
        """The slash commands and context menus of the bot."""
        return self._tree

    def add_command(self, command: Command, /) -> None:
        """Add a command. A hybrid command also joins :attr:`tree`."""
        self._add_command(command)

    def _add_command(self, command: Command, *, override: bool = False, **scopes: Any) -> None:
        super().add_command(command)
        slash = slash_command_of(command)
        if slash is None or slash.parent is not None:
            return
        try:
            self._tree.add_command(slash, override=override, **scopes)
        except Exception:
            super().remove_command(command.name)
            raise

    def remove_command(self, name: str, /) -> Command | None:
        """Remove a command and return it. The name of an alias removes only the alias."""
        command = super().remove_command(name)
        slash = slash_command_of(command)
        if slash is not None and command is not None and self.get_command(command.name) is not command:
            self._tree._discard(slash)
        return command

    def hybrid_command(self, name: str | None = None, **options: Any) -> Callable[[Callback], HybridCommand]:
        """Create a command for messages and slash commands and add it."""

        def decorator(function: Callback) -> HybridCommand:
            created = hybrid_command(name, **options)(function)
            self.add_command(created)
            return created

        return decorator

    def hybrid_group(self, name: str | None = None, **options: Any) -> Callable[[Callback], HybridGroup]:
        """Create a group for messages and slash commands and add it."""

        def decorator(function: Callback) -> HybridGroup:
            created = hybrid_group(name, **options)(function)
            self.add_command(created)
            return created

        return decorator

    @property
    def help_command(self) -> HelpCommand | None:
        """The help command. Set ``None`` to remove it."""
        return self._help_command

    @help_command.setter
    def help_command(self, value: HelpCommand | None) -> None:
        if value is not None and not isinstance(value, HelpCommand):
            raise TypeError("help_command must be a HelpCommand or None.")
        if self._help_command is not None:
            self._help_command._remove_from(self)
        self._help_command = value
        if value is not None:
            value._add_to(self)

    async def login(self, token: str) -> None:
        """Check the token, load the bot identity and call :meth:`setup_hook`."""
        if not self.intents.message_content:
            _log.warning(
                "The message_content intent is off. Veiled sends every message without its text, "
                "so no text command will start. Slash commands work."
            )
        await super().login(token)

    async def is_owner(self, user: User, /) -> bool:
        """Return whether a user is in ``owner_id`` or ``owner_ids``."""
        if self.owner_id is None and not self.owner_ids:
            raise UnsupportedFeature(
                "Veiled does not tell a bot who owns it. Pass owner_id or owner_ids to the bot."
            )
        return user.id == self.owner_id or user.id in self.owner_ids

    def listen(self, name: str | None = None) -> Callable[[CallbackT], CallbackT]:
        """Register an additional listener for an event such as ``on_message``."""

        def decorator(function: CallbackT) -> CallbackT:
            self.add_listener(function, name)
            return function

        return decorator

    def add_listener(self, func: Callback, /, name: str | None = None) -> None:
        """Register a listener. The name defaults to the name of the function."""
        name = func.__name__ if name is None else name
        require_coroutine(func, "listener")
        if not name.startswith("on_"):
            raise ClientException(f"The name of a listener must start with on_, not {name!r}.")
        assert_supported_event(name.removeprefix("on_"), self._extra_events)
        self._listeners.setdefault(name, []).append(func)

    def remove_listener(self, func: Callback, /, name: str | None = None) -> None:
        """Remove a listener. An unknown listener has no effect."""
        name = func.__name__ if name is None else name
        listeners = self._listeners.get(name, [])
        if func in listeners:
            listeners.remove(func)
        if not listeners:
            self._listeners.pop(name, None)

    def check(self, func: CheckT, /) -> CheckT:
        """Register a check for every command."""
        self.add_check(func)
        return func

    def check_once(self, func: CheckT, /) -> CheckT:
        """Register a check that runs once for each message, also when the message starts a subcommand."""
        self.add_check(func, call_once=True)
        return func

    def add_check(self, func: Callable[..., Any], /, *, call_once: bool = False) -> None:
        """Register a check for every command."""
        (self._once_checks if call_once else self._checks).append(func)

    def remove_check(self, func: Callable[..., Any], /, *, call_once: bool = False) -> None:
        """Remove a check. An unknown check has no effect."""
        checks = self._once_checks if call_once else self._checks
        if func in checks:
            checks.remove(func)

    async def can_run(self, ctx: Context[Any], /, *, call_once: bool = False) -> bool:
        """Run the checks of the bot."""
        for check in tuple(self._once_checks if call_once else self._checks):
            if not await maybe_await(check(ctx)):
                return False
        return True

    def before_invoke(self, coro: CallbackT, /) -> CallbackT:
        """Register a function that runs before every command."""
        require_coroutine(coro, "hook")
        self._hooks.before = coro
        return coro

    def after_invoke(self, coro: CallbackT, /) -> CallbackT:
        """Register a function that runs after every command."""
        require_coroutine(coro, "hook")
        self._hooks.after = coro
        return coro

    @property
    def cogs(self) -> Mapping[str, Cog]:
        """The cogs by name."""
        return MappingProxyType(self._cogs)

    def get_cog(self, name: str, /) -> Cog | None:
        """Return a cog by name."""
        return self._cogs.get(name)

    async def add_cog(
        self,
        cog: Cog,
        /,
        *,
        override: bool = False,
        room: Object | None = None,
        rooms: Sequence[Object] = (),
    ) -> None:
        """Add a cog. ``override`` replaces a cog with the same name.

        ``room`` or ``rooms`` limits its slash commands to these rooms.
        """
        if not isinstance(cog, Cog):
            raise TypeError("A cog must be an instance of a Cog class.")
        name = cog.qualified_name
        if name in self._cogs:
            if not override:
                raise ClientException(f"The bot already has a cog named {name!r}.")
            await self.remove_cog(name)
        await cog._attach(self, override, {"room": room, "rooms": rooms})
        self._cogs[name] = cog

    async def remove_cog(self, name: str, /) -> Cog | None:
        """Remove a cog and return it."""
        cog = self._cogs.pop(name, None)
        if cog is None:
            return None
        if self.help_command is not None and self.help_command.cog is cog:
            self.help_command.cog = None
        cog._detach(self)
        await cog._unload()
        return cog

    @property
    def extensions(self) -> Mapping[str, ModuleType]:
        """The loaded extensions by name."""
        return self._extensions.loaded

    async def load_extension(self, name: str, *, package: str | None = None) -> None:
        """Import a module and call its ``setup(bot)`` coroutine function."""
        await self._extensions.load(name, package)

    async def unload_extension(self, name: str, *, package: str | None = None) -> None:
        """Remove what an extension added and call its optional ``teardown(bot)`` function."""
        await self._extensions.unload(name, package)

    async def reload_extension(self, name: str, *, package: str | None = None) -> None:
        """Load an extension again. If that fails, the old version returns."""
        await self._extensions.reload(name, package)

    async def get_prefix(self, message: Message, /) -> list[str] | str:
        """Return the prefixes for a message."""
        prefix: Any = self.command_prefix
        if callable(prefix):
            prefix = await maybe_await(prefix(self, message))
        if isinstance(prefix, str):
            return prefix
        if not isinstance(prefix, Iterable):
            raise TypeError(f"command_prefix must be a text or several texts, not {type(prefix).__name__}.")
        prefixes = list(prefix)
        if not all(isinstance(item, str) for item in prefixes):
            raise TypeError("command_prefix must contain only texts.")
        return prefixes

    @overload
    async def get_context(self, origin: Message | Interaction[Any], /) -> Context[Bot]: ...

    @overload
    async def get_context(
        self, origin: Message | Interaction[Any], /, *, cls: type[ContextT]
    ) -> ContextT: ...

    async def get_context(self, origin: Message | Interaction[Any], /, *, cls: type[Any] = Context) -> Any:
        """Read the prefix and the command name of a message. Check ``ctx.valid`` before you use it.

        A slash command gives a context too.
        """
        if isinstance(origin, Interaction):
            return cls.from_interaction(origin)
        view = StringView(origin.content)
        ctx = cls(message=origin, bot=self, view=view)
        if self.user is not None and origin.author.id == self.user.id:
            return ctx
        prefixes = await self.get_prefix(origin)
        for prefix in [prefixes] if isinstance(prefixes, str) else prefixes:
            if view.skip_string(prefix):
                break
        else:
            return ctx
        if self.strip_after_prefix:
            view.skip_ws()
        ctx.prefix = prefix
        ctx.invoked_with = view.get_word()
        ctx.command = self.all_commands.find(ctx.invoked_with)
        return ctx

    async def invoke(self, ctx: Context[Any], /) -> None:
        """Run the command of a context and dispatch the command events."""
        if ctx.command is None:
            if ctx.invoked_with:
                error = CommandNotFound(f'Command "{ctx.invoked_with}" is not found')
                self.dispatch("command_error", ctx, error)
            return
        command = ctx.command
        self.dispatch("command", ctx)
        try:
            if not await self.can_run(ctx, call_once=True):
                raise CheckFailure("The global check once functions failed.")
            await command.invoke(ctx)
        except CommandError as error:
            await (ctx.command or command).dispatch_error(ctx, error)
        else:
            self.dispatch("command_completion", ctx)

    async def process_commands(self, message: Message, /) -> None:
        """Run the command in a message. Messages of bots, webhooks and Veiled start no command.

        If you replace ``on_message``, call this method there.
        """
        if message.author.bot or message.webhook_id is not None or message.is_system():
            return
        await self.invoke(await self.get_context(message))

    async def on_message(self, message: Message, /) -> None:
        """Run the command in a new message."""
        await self.process_commands(message)

    async def on_command_error(self, context: Context[Any], exception: CommandError, /) -> None:
        """Log an error that no command, cog or listener handles."""
        command, cog = context.command, context.cog
        handled = (
            "on_command_error" in self._listeners
            or (command is not None and command.has_error_handler())
            or (cog is not None and cog.has_error_handler())
        )
        if not handled:
            _log.error("Ignoring exception in command %s", command, exc_info=exception)

    def _find_user(self, name: str) -> User | None:
        return self._state.users.find(name)

    def _handlers(self, event: str) -> list[Callback]:
        return [*super()._handlers(event), *self._listeners.get(f"on_{event}", ())]

    def _remove_listeners_of(self, belongs: Callable[[str | None], bool]) -> None:
        for name, listeners in tuple(self._listeners.items()):
            for listener in tuple(listeners):
                if belongs(listener.__module__):
                    self.remove_listener(listener, name)

    async def _close(self) -> None:
        for name in tuple(self.extensions):
            try:
                await self.unload_extension(name)
            except Exception:
                _log.exception("The extension %s did not unload cleanly.", name)
        for name in tuple(self._cogs):
            await self.remove_cog(name)
        await super()._close()
