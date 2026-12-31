from __future__ import annotations

import copy
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Self, TypeVar

from ..callables import Callback, is_method, maybe_await
from ..enums import AppCommandOptionType
from ..payload import Payload
from .base import Invokable, permission_text, refuse_nsfw
from .errors import AppCommandError, CheckFailure, CommandSignatureMismatch
from .names import check_description, check_name, summary_of
from .namespace import Namespace
from .parameters import Parameter, read_options
from .transformers import run_transformer

if TYPE_CHECKING:
    from ..interactions import Interaction
    from .choice import Choice
    from .groups import Group

__all__ = ("Command", "command")

CallbackT = TypeVar("CallbackT", bound=Callback)


class Command(Invokable):
    """A slash command. Use :func:`command` or :meth:`CommandTree.command` to create it."""

    def __init__(
        self,
        *,
        name: str,
        description: str,
        callback: Callback,
        nsfw: bool = False,
        parent: Group | None = None,
        extras: dict[Any, Any] | None = None,
    ) -> None:
        refuse_nsfw(nsfw)
        self._open(callback, extras)
        self.name = check_name(name)
        self.description = check_description(description)
        self.parent = parent
        self.binding: Any = None
        self._params = self._read_params()
        for param in self._params.values():
            param.command = self

    def _read_params(self) -> dict[str, Parameter]:
        return read_options(self.callback)

    def _copy(self, parent: Group | None, binding: Any, copies: dict[Any, Any]) -> Self:
        clone = copy.copy(self)
        clone.parent = parent
        clone.binding = copies.get(self.binding, binding)
        clone.checks = list(self.checks)
        clone._params = {name: copy.copy(param) for name, param in self._params.items()}
        for param in clone._params.values():
            param.command = clone
        copies[self] = clone
        return clone

    @property
    def parameters(self) -> list[Parameter]:
        """The options."""
        return list(self._params.values())

    def get_parameter(self, name: str) -> Parameter | None:
        """Return an option by its Python name."""
        return self._params.get(name)

    @property
    def root_parent(self) -> Group | None:
        """The outermost group."""
        return self.parent and (self.parent.parent or self.parent)

    @property
    def qualified_name(self) -> str:
        """The full name, such as ``tag add``."""
        return f"{self.parent.qualified_name} {self.name}" if self.parent else self.name

    def autocomplete(self, name: str) -> Callable[[CallbackT], CallbackT]:
        """Register the function that suggests values for an option.

        It receives the interaction and the text so far, and returns at most 25 choices.
        """

        def decorator(function: CallbackT) -> CallbackT:
            if name not in self._params:
                raise TypeError(f"The command has no parameter {name!r}.")
            self._params[name]._set_autocomplete(function)
            return function

        return decorator

    def to_dict(self) -> Payload:
        """Return the command in the format of the Veiled API."""
        body: Payload = {
            "type": AppCommandOptionType.subcommand.value,
            "name": self.name,
            "description": self.description,
            "options": [param.to_dict() for param in _required_first(self.parameters)],
        }
        if self.parent is None:
            body["default_member_permissions"] = permission_text(self.default_permissions)
        return body

    def _groups(self) -> list[Group]:
        nearest = [self.parent, self.parent.parent] if self.parent else []
        return [group for group in nearest if group is not None]

    async def _can_run(self, interaction: Interaction[Any]) -> bool:
        for owner in dict.fromkeys((*reversed(self._groups()), self.binding)):
            check = getattr(owner, "interaction_check", None)
            if check is not None and not await maybe_await(check(interaction)):
                return False
        return await self._run_checks(interaction)

    async def _invoke(self, interaction: Interaction[Any], namespace: Namespace) -> None:
        if not await self._can_run(interaction):
            raise CheckFailure(f"The check functions for command {self.name!r} failed.")
        arguments = await self._read_arguments(interaction, namespace)
        bound = (self.binding,) if self.binding is not None and is_method(self.callback) else ()
        await self._run_callback(self, *bound, interaction, **arguments)

    async def _read_arguments(self, interaction: Interaction[Any], namespace: Namespace) -> dict[str, Any]:
        known = {param.display_name for param in self._params.values()}
        if any(name not in known for name, _ in namespace):
            raise CommandSignatureMismatch(self)
        arguments = {}
        for name, param in self._params.items():
            if param.display_name in namespace:
                value = namespace[param.display_name]
                arguments[name] = await run_transformer(param._transformer, interaction, value)
            elif param.required:
                raise CommandSignatureMismatch(self)
            else:
                arguments[name] = param.default
        return arguments

    async def _suggest(self, interaction: Interaction[Any], focused: str, value: Any) -> list[Choice[Any]]:
        params = [param for param in self._params.values() if param.display_name == focused]
        if not params or not params[0].autocomplete:
            raise CommandSignatureMismatch(self)
        return await params[0]._suggestions(interaction, value, self.binding)

    async def _handle_error(self, interaction: Interaction[Any], error: AppCommandError) -> None:
        await self._run_error_handler(interaction, error)
        for group in self._groups():
            await group._run_error_handler(interaction, error)
        handler = getattr(self.binding, "cog_app_command_error", None)
        if handler is not None:
            await handler(interaction, error)

    def _handles_errors(self) -> bool:
        own = getattr(self.binding, "has_app_command_error_handler", None)
        groups = any(group._has_error_handler() for group in self._groups())
        return self.on_error is not None or groups or (own is not None and own())

    def __repr__(self) -> str:
        return f"<Command name={self.qualified_name!r}>"


def _required_first(params: list[Parameter]) -> list[Parameter]:
    return sorted(params, key=lambda param: not param.required)


def command(
    *,
    name: str | None = None,
    description: str | None = None,
    nsfw: bool = False,
    extras: dict[Any, Any] | None = None,
) -> Callable[[Callback], Command]:
    """Turn a coroutine function into a slash command. Add it to a :class:`CommandTree`.

    The description defaults to the first paragraph of the docstring.
    """

    def decorator(function: Callback) -> Command:
        return create_command(function, name, description, nsfw=nsfw, extras=extras)

    return decorator


def create_command(
    function: Callback,
    name: str | None,
    description: str | None,
    *,
    nsfw: bool,
    extras: dict[Any, Any] | None,
    parent: Group | None = None,
) -> Command:
    if isinstance(function, Command):
        raise TypeError("The callback is already a command.")
    return Command(
        name=function.__name__.lower() if name is None else name,
        description=summary_of(function) if description is None else description,
        callback=function,
        nsfw=nsfw,
        parent=parent,
        extras=extras,
    )
