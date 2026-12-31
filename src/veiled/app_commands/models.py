from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..enums import AppCommandOptionType, AppCommandType
from ..http import Route
from ..object import Object
from ..payload import Payload, optional_id, optional_str, read_id, read_int, read_objects, read_str
from .choice import Choice

if TYPE_CHECKING:
    from ..state.connection import ConnectionState

__all__ = ("AppCommand", "AppCommandOption")


class AppCommand(Object):
    """A command as Veiled stores it. ``room_id`` is ``None`` for a global command.

    Veiled has no route that changes one command. Change it in the code and call :meth:`CommandTree.sync`.
    """

    def __init__(self, state: ConnectionState, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self._state = state
        self.name = read_str(data, "name")
        self.description = optional_str(data, "description") or ""
        self.type = AppCommandType(read_int(data, "commandType", 1))
        self.room_id = optional_id(data, "roomId")
        self.version = read_int(data, "version")
        self.options = _read_options(data)

    async def delete(self) -> None:
        """Delete the command on Veiled. The next sync creates it again if the code still has it."""
        await self._state.http.request(Route("DELETE", "/bots/@me/commands/{command_id}", command_id=self.id))


class AppCommandOption:
    """An option, a subcommand or a group of an :class:`AppCommand`."""

    def __init__(self, data: Payload) -> None:
        self.type = AppCommandOptionType(read_int(data, "type"))
        self.name = read_str(data, "name")
        self.description = optional_str(data, "description") or ""
        self.required = data.get("required") is True
        self.autocomplete = data.get("autocomplete") is True
        self.choices: list[Choice[Any]] = [
            Choice(name=read_str(item, "name"), value=item["value"]) for item in data.get("choices") or ()
        ]
        self.options = _read_options(data)

    def __repr__(self) -> str:
        return f"<AppCommandOption name={self.name!r} type={self.type.name}>"


def _read_options(data: Payload) -> list[AppCommandOption]:
    return [AppCommandOption(item) for item in read_objects(data, "options")] if data.get("options") else []
