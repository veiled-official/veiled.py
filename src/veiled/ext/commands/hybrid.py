from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ... import app_commands
from ...app_commands.names import shorten
from ...app_commands.parameters import Parameter as Option
from ...app_commands.parameters import create_option, decorate_options
from ...app_commands.transformers import Transformer, range_transformer
from ...callables import Callback, maybe_await
from .arguments import ArgumentParser
from .context import Context
from .converter import Greedy, Range, is_optional, run_converters, unwrap_annotated
from .core import Command, create_command
from .errors import HybridCommandError
from .flags import FlagConverter
from .groups import Group
from .parameters import Parameter

if TYPE_CHECKING:
    from ...app_commands.namespace import Namespace
    from ...interactions import Interaction

__all__ = ("HybridCommand", "HybridGroup", "hybrid_command", "hybrid_group")


class TextConverter(Transformer):
    """Shows a parameter as a text option. The converter of the text command reads the text."""

    async def transform(self, interaction: Interaction[Any], value: Any, /) -> Any:
        return value


class HybridAppCommand(app_commands.Command):
    """The slash command of a hybrid command."""

    def __init__(self, wrapped: HybridCommand | HybridGroup, *, name: str) -> None:
        self.wrapped = wrapped
        super().__init__(
            name=name,
            description=wrapped._slash_description(),
            callback=wrapped.callback,
            extras=wrapped.extras,
        )

    def _read_params(self) -> dict[str, Option]:
        options = {name: _create_option(param) for name, param in self.wrapped.params.items()}
        decorate_options(self.callback, options)
        return options

    async def _can_run(self, interaction: Interaction[Any]) -> bool:
        cog = self.wrapped.cog
        if cog is not None and not await maybe_await(cog.interaction_check(interaction)):
            return False
        return await self._run_checks(interaction)

    async def _suggest(
        self, interaction: Interaction[Any], focused: str, value: Any
    ) -> list[app_commands.Choice[Any]]:
        self.binding = self.wrapped.cog
        return await super()._suggest(interaction, focused, value)

    async def _invoke(self, interaction: Interaction[Any], namespace: Namespace) -> None:
        ctx = await interaction.client.get_context(interaction)
        ctx.command = self.wrapped
        ctx.invoked_with = self.wrapped.name
        ctx.invoked_parents = [group.name for group in reversed(self.wrapped.parents)]
        try:
            if not await self._can_run(interaction):
                raise app_commands.CheckFailure(f"The check functions for command {self.name!r} failed.")
            arguments = await self._read_arguments(interaction, namespace)
        except app_commands.AppCommandError as error:
            interaction.command_failed = True
            await self.wrapped.dispatch_error(ctx, HybridCommandError(error))
            return
        ctx._option_values = {
            name: value for name, value in arguments.items() if self._params[name].display_name in namespace
        }
        await ctx.bot.invoke(ctx)
        if ctx.command_failed:
            interaction.command_failed = True


class HybridCommand(Command):
    """A command that works as a text command and as a slash command.

    ``with_app_command=False`` leaves the slash command out.
    """

    app_command: HybridAppCommand | None

    def __init__(self, callback: Callback, *, with_app_command: bool = True, **options: Any) -> None:
        super().__init__(callback, **options)
        self.with_app_command = with_app_command
        self.app_command = HybridAppCommand(self, name=self.name) if with_app_command else None

    def _slash_description(self) -> str:
        return shorten(self.description or self.short_doc)

    def _copy(self, defaults: dict[str, Any], copies: dict[Command, Command]) -> Any:
        clone = super()._copy(defaults, copies)
        clone.app_command = _copy_slash(self.app_command, clone)
        return clone

    def autocomplete(self, name: str) -> Callable[[Callback], Callback]:
        """Register the function that suggests values for an option of the slash command."""
        return _require_slash(self.app_command).autocomplete(name)

    async def _read_arguments(self, ctx: Context[Any]) -> None:
        await _read_hybrid_arguments(self, ctx)


class HybridGroup(Group):
    """A group that works with text commands and slash commands.

    Users cannot start a slash command that has subcommands. ``fallback`` names a subcommand that runs the
    callback of the group. ``invoke_without_command`` is on unless you turn it off.
    """

    def __init__(
        self,
        callback: Callback,
        *,
        fallback: str | None = None,
        with_app_command: bool = True,
        **options: Any,
    ) -> None:
        super().__init__(callback, **{"invoke_without_command": True, **options})
        self.fallback = fallback
        self.with_app_command = with_app_command
        self.app_command: app_commands.Group | None = None
        self._fallback_command: HybridAppCommand | None = None
        if with_app_command:
            self._create_slash_group()

    def _create_slash_group(self) -> None:
        slash = app_commands.Group(name=self.name, description=self._slash_description())
        slash.module = self.callback.__module__
        slash.default_permissions = getattr(self.callback, "__app_command_permissions__", None)
        slash._room_ids = getattr(self.callback, "__app_command_rooms__", None)
        if self.fallback is not None:
            self._fallback_command = HybridAppCommand(self, name=self.fallback)
            slash.add_command(self._fallback_command)
        self.app_command = slash

    def _slash_description(self) -> str:
        return shorten(self.description or self.short_doc)

    def _copy(self, defaults: dict[str, Any], copies: dict[Command, Command]) -> Any:
        clone = super()._copy(defaults, copies)
        if clone.app_command is not None and self._fallback_command is not None:
            fresh = _copy_slash(self._fallback_command, clone)
            assert fresh is not None
            clone._fallback_command = fresh
            clone.app_command.add_command(fresh, override=True)
        return clone

    def autocomplete(self, name: str) -> Callable[[Callback], Callback]:
        """Register the function that suggests values for an option of the fallback command."""
        return _require_slash(self._fallback_command).autocomplete(name)

    async def _read_arguments(self, ctx: Context[Any]) -> None:
        await _read_hybrid_arguments(self, ctx)

    def add_command(self, command: Command, /) -> None:
        """Add a subcommand. A hybrid subcommand also joins the slash command."""
        super().add_command(command)
        slash = slash_command_of(command)
        if slash is not None and self.app_command is not None:
            try:
                self.app_command.add_command(slash)
            except Exception:
                super().remove_command(command.name)
                raise

    def remove_command(self, name: str, /) -> Command | None:
        """Remove a subcommand and return it."""
        command = super().remove_command(name)
        slash = slash_command_of(command)
        if slash is not None and self.app_command is not None and slash.name == name:
            self.app_command.remove_command(name)
        return command

    def command(self, name: str | None = None, cls: Any = None, **options: Any) -> Any:
        """Create a hybrid subcommand and add it."""
        return super().command(name, cls or HybridCommand, **options)

    def group(self, name: str | None = None, cls: Any = None, **options: Any) -> Any:
        """Create a hybrid subgroup and add it."""
        return super().group(name, cls or HybridGroup, **options)


def slash_command_of(command: Any) -> app_commands.Command | app_commands.Group | None:
    return command.app_command if isinstance(command, (HybridCommand, HybridGroup)) else None


async def _read_hybrid_arguments(command: Command, ctx: Context[Any]) -> None:
    values = ctx._option_values
    if values is None:
        await ArgumentParser(ctx, command).parse()
        return
    ctx.args = [ctx] if command.cog is None else [command.cog, ctx]
    ctx.kwargs = {}
    for name, param in command.params.items():
        ctx.current_parameter = param
        value = (
            await _read_value(ctx, param, values[name]) if name in values else await param.get_default(ctx)
        )
        if param.kind is param.KEYWORD_ONLY:
            ctx.kwargs[name] = value
        else:
            ctx.args.append(value)
    ctx.current_parameter = None


async def _read_value(ctx: Context[Any], param: Parameter, value: Any) -> Any:
    if _find_native(param) is not None:
        return value
    ctx.current_argument = value
    return await run_converters(ctx, param.converter, value, param)


def _create_option(param: Parameter) -> Option:
    if param.kind is param.VAR_POSITIONAL:
        raise TypeError(f"A slash command cannot have the parameter *{param.name}.")
    converter = unwrap_annotated(param.converter)
    if isinstance(converter, Greedy) or _is_flags(converter):
        raise TypeError(f"A slash command cannot use {converter!r}. Pass with_app_command=False.")
    transformer = _find_native(param) or TextConverter()
    required = param.required and not is_optional(converter)
    option = Option(param.name, transformer, default=None, required=required)
    if param.description:
        option.description = param.description
    return option


def _find_native(param: Parameter) -> Transformer | None:
    converter = unwrap_annotated(param.converter)
    native = create_option(param.name, _translate(converter), None)
    if native is None:
        return None
    return native._transformer


def _translate(converter: Any) -> Any:
    range_class: Any = Range
    if isinstance(converter, range_class):
        return range_transformer(converter.annotation, converter.min, converter.max)
    return converter


def _is_flags(converter: Any) -> bool:
    return isinstance(converter, type) and issubclass(converter, FlagConverter)


def _copy_slash(slash: HybridAppCommand | None, wrapped: Any) -> HybridAppCommand | None:
    if slash is None:
        return None
    clone = slash._copy(None, None, {})
    clone.wrapped = wrapped
    return clone


def _require_slash(slash: HybridAppCommand | None) -> HybridAppCommand:
    if slash is None:
        raise TypeError("This command has no slash command.")
    return slash


def hybrid_command(name: str | None = None, **options: Any) -> Callable[[Callback], HybridCommand]:
    """Turn a coroutine function into a :class:`HybridCommand`."""

    def decorator(function: Callback) -> HybridCommand:
        return create_command(HybridCommand, function, name, options)

    return decorator


def hybrid_group(name: str | None = None, **options: Any) -> Callable[[Callback], HybridGroup]:
    """Turn a coroutine function into a :class:`HybridGroup`."""

    def decorator(function: Callback) -> HybridGroup:
        return create_command(HybridGroup, function, name, options)

    return decorator
