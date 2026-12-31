from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Sequence
from typing import TYPE_CHECKING, Any, Generic, TypeAlias, TypeVar

from ..callables import Callback, require_coroutine
from ..enums import AppCommandOptionType, AppCommandType, InteractionType
from ..errors import ClientException, HTTPException, NotFound
from ..http import Route
from ..interactions.resolved import ResolvedData
from ..payload import Payload, read_id, read_int, read_objects, read_str
from .base import room_ids
from .commands import Command, create_command
from .context_menu import ContextMenu, create_menu
from .errors import (
    AppCommandError,
    CommandAlreadyRegistered,
    CommandLimitReached,
    CommandNotFound,
    CommandSyncFailure,
)
from .groups import Group
from .models import AppCommand
from .namespace import Namespace

if TYPE_CHECKING:
    from ..client import Client
    from ..interactions import Interaction
    from ..object import Object
    from ..room import Room

__all__ = ("CommandTree",)

_log = logging.getLogger(__name__)

ClientT = TypeVar("ClientT", bound="Client")
CallbackT = TypeVar("CallbackT", bound=Callback)
AnyCommand: TypeAlias = Command | ContextMenu | Group
Scope: TypeAlias = "Object | Room | None"
Key: TypeAlias = tuple[AppCommandType, str]

LIMITS = {AppCommandType.chat_input: 100, AppCommandType.user: 15, AppCommandType.message: 15}
NESTED = (AppCommandOptionType.subcommand.value, AppCommandOptionType.subcommand_group.value)


class CommandTree(Generic[ClientT]):
    """The application commands of a client. A client has one tree.

    Users see new and changed commands only after :meth:`sync`. With ``fallback_to_global``, a command that a
    room does not have runs the global command with the same name.
    """

    def __init__(self, client: ClientT, *, fallback_to_global: bool = True) -> None:
        if client._interactions.tree is not None:
            raise ClientException("This client already has a command tree.")
        client._interactions.tree = self
        self.client = client
        self.fallback_to_global = fallback_to_global
        self._state = client._state
        self._scopes: dict[int | None, dict[Key, AnyCommand]] = {}

    def add_command(
        self,
        command: AnyCommand,
        /,
        *,
        room: Scope = None,
        rooms: Sequence[Object | Room] = (),
        override: bool = False,
    ) -> None:
        """Add a command, a context menu or a group. Without a room it becomes a global command."""
        if not isinstance(command, (Command, ContextMenu, Group)):
            raise TypeError(f"Pass a Command, a ContextMenu or a Group, not {type(command).__name__}.")
        if not isinstance(command, ContextMenu) and command.parent is not None:
            command = command.root_parent or command
        scopes = self._scope_ids(command, room, rooms)
        key = _key(command)
        for scope in scopes:
            self._check_space(scope, key, override)
        for scope in scopes:
            self._scopes.setdefault(scope, {})[key] = command

    def _scope_ids(
        self, command: AnyCommand, room: Scope, rooms: Sequence[Object | Room]
    ) -> list[int | None]:
        if room is not None and rooms:
            raise TypeError("Pass room or rooms, not both.")
        if room is not None:
            return [room.id]
        found = room_ids(rooms) or command._room_ids
        return [*found] if found else [None]

    def _check_space(self, scope: int | None, key: Key, override: bool) -> None:
        commands = self._scopes.get(scope, {})
        if key in commands:
            if not override:
                raise CommandAlreadyRegistered(key[1], scope)
            return
        limit = LIMITS[key[0]]
        if sum(kind is key[0] for kind, _ in commands) >= limit:
            raise CommandLimitReached(scope, limit, key[0])

    def remove_command(
        self, command: str, /, *, room: Scope = None, type: AppCommandType = AppCommandType.chat_input
    ) -> AnyCommand | None:
        """Remove a command from the tree and return it. Veiled keeps it until the next sync."""
        return self._commands(room).pop((type, command), None)

    def clear_commands(self, *, room: Scope, type: AppCommandType | None = None) -> None:
        """Remove every command of a room, or every global command with ``room=None``."""
        commands = self._commands(room)
        for key in [key for key in commands if type is None or key[0] is type]:
            del commands[key]

    def get_command(
        self, command: str, /, *, room: Scope = None, type: AppCommandType = AppCommandType.chat_input
    ) -> AnyCommand | None:
        """Return a command by name."""
        return self._commands(room).get((type, command))

    def get_commands(self, *, room: Scope = None, type: AppCommandType | None = None) -> list[AnyCommand]:
        """Return the commands of a room, or the global commands."""
        return [
            command for (kind, _), command in self._commands(room).items() if type is None or kind is type
        ]

    def walk_commands(
        self, *, room: Scope = None, type: AppCommandType = AppCommandType.chat_input
    ) -> Iterator[AnyCommand]:
        """Iterate over the commands, including subcommands."""
        for command in self.get_commands(room=room, type=type):
            yield command
            if isinstance(command, Group):
                yield from command.walk_commands()

    def copy_global_to(self, *, room: Object | Room) -> None:
        """Copy the global commands to a room. This helps to test commands in one room."""
        target = {**self._commands(room), **self._commands(None)}
        for kind, limit in LIMITS.items():
            if sum(key[0] is kind for key in target) > limit:
                raise CommandLimitReached(room.id, limit, kind)
        self._scopes[room.id] = target

    def command(
        self,
        *,
        name: str | None = None,
        description: str | None = None,
        nsfw: bool = False,
        room: Scope = None,
        rooms: Sequence[Object | Room] = (),
        extras: dict[Any, Any] | None = None,
    ) -> Callable[[Callback], Command]:
        """Create a slash command and add it."""

        def decorator(function: Callback) -> Command:
            created = create_command(function, name, description, nsfw=nsfw, extras=extras)
            self.add_command(created, room=room, rooms=rooms)
            return created

        return decorator

    def context_menu(
        self,
        *,
        name: str | None = None,
        nsfw: bool = False,
        room: Scope = None,
        rooms: Sequence[Object | Room] = (),
        extras: dict[Any, Any] | None = None,
    ) -> Callable[[Callback], ContextMenu]:
        """Create a context menu and add it."""

        def decorator(function: Callback) -> ContextMenu:
            created = create_menu(function, name, nsfw=nsfw, extras=extras)
            self.add_command(created, room=room, rooms=rooms)
            return created

        return decorator

    async def sync(self, *, room: Scope = None) -> list[AppCommand]:
        """Replace the commands on Veiled with those of the tree, for one room or globally.

        Veiled deletes every command of that scope that the tree does not have.
        """
        body = [command.to_dict() for command in self.get_commands(room=room)]
        try:
            answer = await self._state.http.request(_ROUTE_PUT, json=body, query=_query(room))
        except HTTPException as error:
            if error.status == 400:
                raise CommandSyncFailure(error) from error
            raise
        return self._read(answer, room)

    async def fetch_commands(self, *, room: Scope = None) -> list[AppCommand]:
        """Load the commands of a room, or the global commands."""
        return self._read(await self._state.http.request(_ROUTE_GET, query=_query(room)), room)

    async def fetch_command(self, command_id: int, /, *, room: Scope = None) -> AppCommand:
        """Load one command. An unknown ID raises :exc:`veiled.NotFound`."""
        for command in await self.fetch_commands(room=room):
            if command.id == command_id:
                return command
        raise NotFound(404, f"Veiled did not return the command {command_id}.")

    async def interaction_check(self, interaction: Interaction[ClientT], /) -> bool:
        """Decide whether any command runs."""
        return True

    async def on_error(self, interaction: Interaction[ClientT], error: AppCommandError, /) -> None:
        """Handle an error. The default logs errors that no command, group or cog handles."""
        command = interaction.command
        if command is None:
            _log.error("Ignoring exception in the command tree", exc_info=error)
        elif not command._handles_errors():
            _log.error("Ignoring exception in command %r", command.qualified_name, exc_info=error)

    def error(self, coro: CallbackT) -> CallbackT:
        """Register the error handler of the tree. It receives the interaction and the error."""
        require_coroutine(coro, "error handler")
        self.on_error = coro  # type: ignore[method-assign]
        return coro

    def _read(self, answer: object, room: Scope) -> list[AppCommand]:
        found = [AppCommand(self._state, data) for data in read_objects(answer, "commands")]
        wanted = None if room is None else room.id
        return [command for command in found if command.room_id == wanted]

    def _commands(self, room: Scope) -> dict[Key, AnyCommand]:
        return self._scopes.setdefault(None if room is None else room.id, {})

    def _discard(self, command: AnyCommand) -> None:
        for scope in self._scopes.values():
            for key in [key for key, found in scope.items() if found is command]:
                del scope[key]

    def _remove_module(self, belongs: Callable[[str | None], bool]) -> None:
        for commands in self._scopes.values():
            for key in [key for key, command in commands.items() if belongs(command.module)]:
                del commands[key]

    async def _call(self, interaction: Interaction[Any]) -> None:
        suggesting = interaction.type is InteractionType.autocomplete
        try:
            if suggesting:
                await self._suggest(interaction)
            elif await self.interaction_check(interaction):
                await self._run(interaction)
            else:
                interaction.command_failed = True
        except AppCommandError as error:
            interaction.command_failed = True
            if suggesting:
                _log.error("Ignoring exception in an autocomplete function", exc_info=error)
                return
            try:
                if interaction.command is not None:
                    await interaction.command._handle_error(interaction, error)
            finally:
                await self.on_error(interaction, error)
        else:
            if not suggesting and not interaction.command_failed:
                self.client.dispatch("app_command_completion", interaction, interaction.command)

    async def _run(self, interaction: Interaction[Any]) -> None:
        data = interaction.data
        resolved = ResolvedData(interaction)
        if read_int(data, "type", 1) != AppCommandType.chat_input.value:
            menu = self._find_menu(interaction)
            interaction.command = menu
            target_id = read_id(data, "target_id")
            find = resolved.user if menu.type is AppCommandType.user else resolved.message
            await menu._invoke(interaction, await find(target_id))
            return
        command, options = self._find_command(interaction)
        interaction.command = command
        interaction.namespace = namespace = await _read_namespace(resolved, options)
        await command._invoke(interaction, namespace)

    async def _suggest(self, interaction: Interaction[Any]) -> None:
        command, options = self._find_command(interaction)
        interaction.command = command
        interaction.namespace = Namespace({read_str(item, "name"): item.get("value") for item in options})
        focused = next((item for item in options if item.get("focused") is True), None)
        if focused is None:
            return
        choices = await command._suggest(interaction, read_str(focused, "name"), focused.get("value"))
        if not interaction.response.is_done():
            await interaction.response.autocomplete(choices)

    def _find(self, interaction: Interaction[Any], kind: AppCommandType, name: str) -> AnyCommand:
        found = self._scopes.get(interaction.room_id, {}).get((kind, name))
        if found is None and self.fallback_to_global:
            found = self._scopes.get(None, {}).get((kind, name))
        if found is None:
            raise CommandNotFound(name, [], kind)
        return found

    def _find_menu(self, interaction: Interaction[Any]) -> ContextMenu:
        kind = AppCommandType(read_int(interaction.data, "type"))
        found = self._find(interaction, kind, read_str(interaction.data, "name"))
        assert isinstance(found, ContextMenu)
        return found

    def _find_command(self, interaction: Interaction[Any]) -> tuple[Command, list[Payload]]:
        name = read_str(interaction.data, "name")
        options = _options_of(interaction.data)
        found = self._find(interaction, AppCommandType.chat_input, name)
        parents: list[str] = []
        while options and options[0].get("type") in NESTED:
            parents.append(name)
            name = read_str(options[0], "name")
            child = found.get_command(name) if isinstance(found, Group) else None
            if child is None:
                raise CommandNotFound(name, parents)
            found, options = child, _options_of(options[0])
        if not isinstance(found, Command):
            raise CommandNotFound(name, parents)
        return found, options


_ROUTE_GET = Route("GET", "/bots/@me/commands")
_ROUTE_PUT = Route("PUT", "/bots/@me/commands")


def _query(room: Scope) -> dict[str, int | str] | None:
    return None if room is None else {"roomId": str(room.id)}


def _key(command: AnyCommand) -> Key:
    kind = command.type if isinstance(command, ContextMenu) else AppCommandType.chat_input
    return kind, command.name


def _options_of(data: Payload) -> list[Payload]:
    return read_objects(data, "options") if data.get("options") else []


async def _read_namespace(resolved: ResolvedData, options: list[Payload]) -> Namespace:
    values = {}
    for item in options:
        option_type = AppCommandOptionType(read_int(item, "type"))
        values[read_str(item, "name")] = await resolved.convert(option_type, item.get("value"))
    return Namespace(values)
