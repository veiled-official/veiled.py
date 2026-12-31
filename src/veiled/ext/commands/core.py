from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, Literal, Self, TypeVar, get_args, get_origin

from ...attachment import Attachment
from ...callables import Callback, call_bound, is_method, maybe_await, require_coroutine
from .arguments import ArgumentParser
from .converter import Greedy, is_optional, unwrap_annotated
from .cooldowns import Cooldown, CooldownMapping, MaxConcurrency, invoked_at
from .errors import CheckFailure, CommandError, CommandInvokeError, DisabledCommand
from .hooks import InvokeHooks, run_after, run_before
from .parameters import Parameter, read_parameters

if TYPE_CHECKING:
    from .cog import Cog
    from .context import Context
    from .groups import Group

__all__ = ("Command", "command")

CallbackT = TypeVar("CallbackT", bound=Callback)
Check = Callable[..., Any]


class Command:
    """A command that a user starts with a message."""

    def __init__(
        self,
        callback: Callback,
        *,
        name: str | None = None,
        help: str | None = None,
        brief: str | None = None,
        usage: str | None = None,
        description: str = "",
        aliases: Sequence[str] = (),
        enabled: bool = True,
        hidden: bool = False,
        rest_is_raw: bool = False,
        ignore_extra: bool = True,
        require_var_positional: bool = False,
        cooldown_after_parsing: bool = False,
        checks: Sequence[Check] = (),
        extras: dict[Any, Any] | None = None,
        **options: Any,
    ) -> None:
        if options:
            raise TypeError(f"Unknown command options: {', '.join(sorted(options))}.")
        require_coroutine(callback, "callback of a command")
        if isinstance(aliases, str):
            raise TypeError("aliases must be a list of names, not a text.")
        self.name = callback.__name__ if name is None else name
        self.aliases = list(aliases)
        for label in (self.name, *self.aliases):
            if not isinstance(label, str) or not label or any(char.isspace() for char in label):
                raise TypeError(f"{label!r} is not a command name. A name is a text without spaces.")
        self.callback = callback
        self.help = inspect.cleandoc(help) if help is not None else inspect.getdoc(callback)
        self.brief = brief
        self.usage = usage
        self.description = inspect.cleandoc(description)
        self.enabled = enabled
        self.hidden = hidden
        self.rest_is_raw = rest_is_raw
        self.ignore_extra = ignore_extra
        self.require_var_positional = require_var_positional
        self.cooldown_after_parsing = cooldown_after_parsing
        self.extras = extras or {}
        self.params: dict[str, Parameter] = read_parameters(callback, skip=2 if is_method(callback) else 1)
        self.checks: list[Check] = [*checks, *getattr(callback, "__commands_checks__", ())]
        self.cog: Cog | None = None
        self.parent: Group | None = None
        self._cooldowns: CooldownMapping | None = getattr(callback, "__commands_cooldown__", None)
        self._concurrency: MaxConcurrency | None = getattr(callback, "__commands_max_concurrency__", None)
        self._hooks: InvokeHooks = getattr(callback, "__commands_hooks__", InvokeHooks()).copy()
        self._on_error: Callback | None = None
        self._options: dict[str, Any] = {}

    def _copy(self, defaults: dict[str, Any], copies: dict[Command, Command]) -> Self:
        clone = type(self)(self.callback, **{**defaults, **self._options})
        clone._options = self._options
        clone.checks = list(self.checks)
        clone._cooldowns = self._cooldowns.copy() if self._cooldowns else None
        clone._concurrency = self._concurrency.copy() if self._concurrency else None
        clone._hooks = self._hooks.copy()
        clone._on_error = self._on_error
        copies[self] = clone
        return clone

    def copy(self) -> Self:
        """Return an independent copy of the command."""
        return self._copy({}, {})

    def update(self, **options: Any) -> None:
        """Set command options again, for example ``hidden=True``."""
        fresh = type(self)(self.callback, **{**self._options, **options})
        self._options = {**self._options, **options}
        for name in options:
            setattr(self, name, getattr(fresh, name))

    async def __call__(self, context: Context[Any], /, *args: Any, **kwargs: Any) -> Any:
        """Call the callback directly, without checks, converters and cooldowns."""
        bound = () if self.cog is None else (self.cog,)
        return await self.callback(*bound, context, *args, **kwargs)

    def add_check(self, func: Check, /) -> None:
        """Add a check."""
        self.checks.append(func)

    def remove_check(self, func: Check, /) -> None:
        """Remove a check. An unknown check has no effect."""
        if func in self.checks:
            self.checks.remove(func)

    def error(self, coro: CallbackT, /) -> CallbackT:
        """Register the error handler of this command. It receives the context and the error."""
        require_coroutine(coro, "error handler")
        self._on_error = coro
        return coro

    def before_invoke(self, coro: CallbackT, /) -> CallbackT:
        """Register a function that runs before the callback."""
        require_coroutine(coro, "hook")
        self._hooks.before = coro
        return coro

    def after_invoke(self, coro: CallbackT, /) -> CallbackT:
        """Register a function that runs after the callback, also when the callback raises."""
        require_coroutine(coro, "hook")
        self._hooks.after = coro
        return coro

    def has_error_handler(self) -> bool:
        """Return whether the command has its own error handler."""
        return self._on_error is not None

    @property
    def clean_params(self) -> dict[str, Parameter]:
        """The parameters that the user fills in."""
        return dict(self.params)

    @property
    def parents(self) -> list[Group]:
        """The groups around the command, nearest first."""
        found = []
        parent = self.parent
        while parent is not None:
            found.append(parent)
            parent = parent.parent
        return found

    @property
    def root_parent(self) -> Group | None:
        """The outermost group."""
        return self.parents[-1] if self.parent else None

    @property
    def full_parent_name(self) -> str:
        """The names of the groups, outermost first."""
        return " ".join(parent.name for parent in reversed(self.parents))

    @property
    def qualified_name(self) -> str:
        """The full name, such as ``tag add``."""
        return f"{self.full_parent_name} {self.name}".strip()

    @property
    def cog_name(self) -> str | None:
        """The name of the cog of the command."""
        return self.cog.qualified_name if self.cog else None

    @property
    def short_doc(self) -> str:
        """``brief``, or the first line of ``help``."""
        return self.brief if self.brief is not None else (self.help or "").split("\n", 1)[0]

    @property
    def signature(self) -> str:
        """The parameters as the help command shows them."""
        if self.usage is not None:
            return self.usage
        return " ".join(_describe(param, self.require_var_positional) for param in self.params.values())

    @property
    def cooldown(self) -> Cooldown | None:
        """The limits of the cooldown."""
        return self._cooldowns.original if self._cooldowns else None

    def is_on_cooldown(self, ctx: Context[Any], /) -> bool:
        """Return whether the author has no use left."""
        return self.get_cooldown_retry_after(ctx) > 0

    def get_cooldown_retry_after(self, ctx: Context[Any], /) -> float:
        """Return the seconds until the next use."""
        bucket = self._cooldowns.find(ctx) if self._cooldowns else None
        return bucket.get_retry_after(invoked_at(ctx)) if bucket else 0.0

    def reset_cooldown(self, ctx: Context[Any], /) -> None:
        """Give the uses of the author back."""
        bucket = self._cooldowns.find(ctx) if self._cooldowns else None
        if bucket:
            bucket.reset()

    async def can_run(self, ctx: Context[Any], /) -> bool:
        """Run every check. A failed check returns ``False`` or raises a :exc:`CheckFailure`."""
        if not self.enabled:
            raise DisabledCommand(f"{self.name} command is disabled")
        original, ctx.command = ctx.command, self
        try:
            if not await ctx.bot.can_run(ctx):
                raise CheckFailure(f"The global check functions for command {self.qualified_name} failed.")
            if self.cog is not None and not await maybe_await(self.cog.cog_check(ctx)):
                return False
            for check in self.checks:
                if not await maybe_await(check(ctx)):
                    return False
            return True
        finally:
            ctx.command = original

    async def _read_arguments(self, ctx: Context[Any]) -> None:
        await ArgumentParser(ctx, self).parse()

    async def _prepare(self, ctx: Context[Any]) -> None:
        ctx.command = self
        if not await self.can_run(ctx):
            raise CheckFailure(f"The check functions for command {self.qualified_name} failed.")
        if self._concurrency is not None:
            await self._concurrency.acquire(ctx)
        try:
            if self.cooldown_after_parsing:
                await self._read_arguments(ctx)
            if self._cooldowns is not None:
                await self._cooldowns.check(ctx)
            if not self.cooldown_after_parsing:
                await self._read_arguments(ctx)
            await run_before(ctx)
        except BaseException:
            if self._concurrency is not None:
                self._concurrency.release(ctx)
            raise

    async def _run_callback(self, ctx: Context[Any]) -> None:
        try:
            await self.callback(*ctx.args, **ctx.kwargs)
        except CommandError:
            ctx.command_failed = True
            raise
        except asyncio.CancelledError:
            ctx.command_failed = True
            raise
        except Exception as error:
            ctx.command_failed = True
            raise CommandInvokeError(error) from error
        finally:
            if self._concurrency is not None:
                self._concurrency.release(ctx)
            await run_after(ctx)

    async def invoke(self, ctx: Context[Any], /) -> None:
        """Run the checks, read the arguments and call the callback."""
        await self._prepare(ctx)
        ctx.invoked_subcommand = None
        ctx.subcommand_passed = None
        await self._run_callback(ctx)

    async def reinvoke(self, ctx: Context[Any], /, *, call_hooks: bool = False) -> None:
        """Read the arguments and call the callback without checks and cooldowns."""
        ctx.command = self
        await self._read_arguments(ctx)
        await self._call_again(ctx, call_hooks)

    async def _call_again(self, ctx: Context[Any], call_hooks: bool) -> None:
        if call_hooks:
            await run_before(ctx)
        try:
            await self.callback(*ctx.args, **ctx.kwargs)
        except Exception:
            ctx.command_failed = True
            raise
        finally:
            if call_hooks:
                await run_after(ctx)

    async def dispatch_error(self, ctx: Context[Any], error: CommandError, /) -> None:
        """Send an error to the handlers of the command, the cog and the bot."""
        ctx.command_failed = True
        try:
            if self._on_error is not None:
                await call_bound(self._on_error, self.cog, ctx, error)
            if self.cog is not None:
                await self.cog.cog_command_error(ctx, error)
        finally:
            ctx.bot.dispatch("command_error", ctx, error)

    def __str__(self) -> str:
        return self.qualified_name

    def __repr__(self) -> str:
        return f"<{type(self).__name__} name={self.qualified_name!r}>"


def _describe(param: Parameter, require_var_positional: bool) -> str:
    converter = unwrap_annotated(param.converter)
    name = param.displayed_name or param.name
    greedy = isinstance(converter, Greedy)
    if greedy:
        converter = converter.converter
    optional = is_optional(converter)
    if optional:
        choices = [item for item in get_args(converter) if item is not type(None)]
        converter = choices[0] if len(choices) == 1 else converter
    if converter is Attachment:
        name = f"{name} (upload a file)"
    if get_origin(converter) is Literal:
        name = "|".join(
            f'"{value}"' if isinstance(value, str) else str(value) for value in get_args(converter)
        )
    if param.kind is param.VAR_POSITIONAL:
        return f"<{name}...>" if require_var_positional else f"[{name}...]"
    dots = "..." if greedy else ""
    if param.required:
        return f"[{name}]{dots}" if optional else f"<{name}>{dots}"
    shown = param.displayed_default if param.default not in (None, "") else None
    return f"[{name}={shown}]{dots}" if shown else f"[{name}]{dots}"


def command(
    name: str | None = None, cls: type[Command] = Command, **options: Any
) -> Callable[[Callback], Command]:
    """Turn a coroutine function into a :class:`Command`."""

    def decorator(function: Callback) -> Command:
        return create_command(cls, function, name, options)

    return decorator


CommandT = TypeVar("CommandT", bound=Command)


def create_command(
    cls: type[CommandT], function: Callback, name: str | None, options: dict[str, Any]
) -> CommandT:
    if isinstance(function, Command):
        raise TypeError("The callback is already a command.")
    chosen = options if name is None else {"name": name, **options}
    created = cls(function, **chosen)
    created._options = chosen
    return created
