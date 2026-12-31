from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ...callables import Callback, call_bound

if TYPE_CHECKING:
    from .context import Context


class InvokeHooks:
    """The functions that run before and after a command."""

    def __init__(self) -> None:
        self.before: Callback | None = None
        self.after: Callback | None = None

    def copy(self) -> InvokeHooks:
        hooks = InvokeHooks()
        hooks.before, hooks.after = self.before, self.after
        return hooks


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
