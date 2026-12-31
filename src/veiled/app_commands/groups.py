from __future__ import annotations

import copy
from collections.abc import Callable, Iterator, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Self, TypeVar

from ..callables import Callback, call_bound, members_of, require_coroutine
from ..enums import AppCommandOptionType
from ..payload import Payload
from ..permissions import Permissions
from .base import permission_text, refuse_nsfw
from .commands import Command, create_command
from .errors import AppCommandError, CommandAlreadyRegistered
from .names import check_description, check_name, summary_of

if TYPE_CHECKING:
    from ..interactions import Interaction

__all__ = ("Group",)

CallbackT = TypeVar("CallbackT", bound=Callback)

MAX_CHILDREN = 25


class Group:
    """A slash command with subcommands. A group can hold other groups, one level deep.

    Create an instance, or subclass it and define commands in the class. The options of the class are
    ``name``, ``description``, ``default_permissions`` and ``extras``.
    """

    __group_options__: ClassVar[dict[str, Any]] = {}

    def __init_subclass__(cls, **options: Any) -> None:
        super().__init_subclass__()
        unknown = options.keys() - {"name", "description", "default_permissions", "extras", "nsfw"}
        if unknown:
            raise TypeError(f"Unknown group options: {', '.join(sorted(unknown))}.")
        cls.__group_options__ = {
            "name": cls.__name__.lower(),
            "description": summary_of(cls),
            "default_permissions": getattr(cls, "__app_command_permissions__", None),
            **options,
        }

    def __init__(
        self,
        *,
        name: str | None = None,
        description: str | None = None,
        parent: Group | None = None,
        room_ids: Sequence[int] | None = None,
        nsfw: bool = False,
        default_permissions: Permissions | None = None,
        extras: dict[Any, Any] | None = None,
    ) -> None:
        options = self.__group_options__
        refuse_nsfw(nsfw or options.get("nsfw", False))
        chosen = options.get("name") if name is None else name
        if chosen is None:
            raise TypeError("A group needs a name.")
        self.name = check_name(chosen)
        self.description = check_description(description or options.get("description") or "…")
        self.default_permissions = default_permissions or options.get("default_permissions")
        self.extras: dict[Any, Any] = extras or options.get("extras") or {}
        self.parent: Group | None = None
        self.binding: Any = None
        self.module: str | None = type(self).__module__ if type(self) is not Group else None
        self._room_ids = list(room_ids) if room_ids is not None else None
        self._room_ids = self._room_ids or getattr(self, "__app_command_rooms__", None)
        self._on_error: Callback | None = None
        self._children: dict[str, Command | Group] = {}
        bind_members(self, self.add_command, parent=self)
        if parent is not None:
            parent.add_command(self)

    def _copy(self, parent: Group | None, binding: Any, copies: dict[Any, Any]) -> Self:
        clone = copy.copy(self)
        copies[self] = clone
        clone.parent = parent
        clone.binding = binding
        clone._children = {
            name: child._copy(clone, binding, copies) for name, child in self._children.items()
        }
        return clone

    @property
    def commands(self) -> list[Command | Group]:
        """The subcommands and groups."""
        return list(self._children.values())

    @property
    def root_parent(self) -> Group | None:
        """The outermost group."""
        return self.parent

    @property
    def qualified_name(self) -> str:
        """The full name."""
        return f"{self.parent.name} {self.name}" if self.parent else self.name

    def walk_commands(self) -> Iterator[Command | Group]:
        """Iterate over every subcommand, including those of groups inside."""
        for child in self.commands:
            yield child
            if isinstance(child, Group):
                yield from child.walk_commands()

    def get_command(self, name: str, /) -> Command | Group | None:
        """Return a subcommand by name."""
        return self._children.get(name)

    def add_command(self, command: Command | Group, /, *, override: bool = False) -> None:
        """Add a subcommand or a group."""
        if not isinstance(command, (Command, Group)):
            raise TypeError(f"Pass a Command or a Group, not {type(command).__name__}.")
        if isinstance(command, Group) and (
            self.parent is not None or any(isinstance(child, Group) for child in command.commands)
        ):
            raise ValueError("Veiled allows groups only one level deep.")
        if command.name in self._children and not override:
            raise CommandAlreadyRegistered(command.name, room_id=None)
        if command.name not in self._children and len(self._children) >= MAX_CHILDREN:
            raise ValueError(f"A group can hold at most {MAX_CHILDREN} commands.")
        self._children[command.name] = command
        command.parent = self

    def remove_command(self, name: str, /) -> Command | Group | None:
        """Remove a subcommand and return it."""
        command = self._children.pop(name, None)
        if command is not None:
            command.parent = None
        return command

    def command(
        self,
        *,
        name: str | None = None,
        description: str | None = None,
        nsfw: bool = False,
        extras: dict[Any, Any] | None = None,
    ) -> Callable[[Callback], Command]:
        """Create a subcommand and add it."""

        def decorator(function: Callback) -> Command:
            created = create_command(function, name, description, nsfw=nsfw, extras=extras, parent=self)
            self.add_command(created)
            return created

        return decorator

    async def interaction_check(self, interaction: Interaction[Any], /) -> bool:
        """Decide whether the commands of the group run."""
        return True

    async def on_error(self, interaction: Interaction[Any], error: AppCommandError, /) -> None:
        """Handle an error of a command of the group."""

    def error(self, coro: CallbackT) -> CallbackT:
        """Register the error handler of the group. It receives the interaction and the error."""
        require_coroutine(coro, "error handler")
        self._on_error = coro
        return coro

    def to_dict(self) -> Payload:
        """Return the group in the format of the Veiled API."""
        body: Payload = {
            "type": 1 if self.parent is None else AppCommandOptionType.subcommand_group.value,
            "name": self.name,
            "description": self.description,
            "options": [child.to_dict() for child in self.commands],
        }
        if self.parent is None:
            body["default_member_permissions"] = permission_text(self.default_permissions)
        return body

    async def _run_error_handler(self, interaction: Interaction[Any], error: AppCommandError) -> None:
        if self._on_error is not None:
            await call_bound(self._on_error, self.binding, interaction, error)
        else:
            await self.on_error(interaction, error)

    def _has_error_handler(self) -> bool:
        return self._on_error is not None or type(self).on_error is not Group.on_error

    def __repr__(self) -> str:
        return f"<Group name={self.qualified_name!r}>"


def bind_members(owner: Any, add: Callable[[Command | Group], None], *, parent: Group | None) -> None:
    """Give ``owner`` its own copy of every command that its class defines."""
    found = {
        name: value for name, value in members_of(type(owner)).items() if isinstance(value, (Command, Group))
    }
    copies: dict[Any, Any] = {}
    for original in dict.fromkeys(found.values()):
        if original.parent is None:
            add(original._copy(parent, owner, copies))
    for name, original in found.items():
        if original in copies:
            setattr(owner, name, copies[original])
