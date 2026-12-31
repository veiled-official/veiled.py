from __future__ import annotations

import inspect
from collections.abc import Callable, Coroutine
from typing import TYPE_CHECKING, Any, TypeAlias

if TYPE_CHECKING:
    from .context import Context

Callback: TypeAlias = Callable[..., Coroutine[Any, Any, Any]]


def is_method(function: Callable[..., Any]) -> bool:
    """Return whether a function was defined in a class and still needs ``self``."""
    if inspect.ismethod(function):
        return False
    owner = getattr(inspect.unwrap(function), "__qualname__", "").rpartition(".")[0]
    return bool(owner) and not owner.endswith("<locals>")


def require_coroutine(function: Any, role: str) -> None:
    if not inspect.iscoroutinefunction(function):
        raise TypeError(f"The {role} must be a coroutine function.")


async def maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


class InvokeHooks:
    """The functions that run before and after a command."""

    def __init__(self) -> None:
        self.before: Callback | None = None
        self.after: Callback | None = None

    def copy(self) -> InvokeHooks:
        hooks = InvokeHooks()
        hooks.before, hooks.after = self.before, self.after
        return hooks


async def call_bound(function: Callback, cog: Any, *args: Any) -> None:
    if cog is not None and is_method(function):
        await function(cog, *args)
    else:
        await function(*args)


async def run_before(ctx: Context[Any]) -> None:
    command, cog = ctx.command, ctx.cog
    if command is not None and command._hooks.before is not None:
        await call_bound(command._hooks.before, cog, ctx)
    if cog is not None:
        await cog.cog_before_invoke(ctx)
    if ctx.bot._hooks.before is not None:
        await ctx.bot._hooks.before(ctx)


async def run_after(ctx: Context[Any]) -> None:
    command, cog = ctx.command, ctx.cog
    if command is not None and command._hooks.after is not None:
        await call_bound(command._hooks.after, cog, ctx)
    if cog is not None:
        await cog.cog_after_invoke(ctx)
    if ctx.bot._hooks.after is not None:
        await ctx.bot._hooks.after(ctx)
