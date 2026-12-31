from __future__ import annotations

from typing import Any, ClassVar, Self

from ... import app_commands
from ...app_commands.names import shorten
from .cog import Cog
from .hybrid import slash_command_of

__all__ = ("GroupCog",)


class GroupCog(Cog):
    """A cog whose slash commands become subcommands of one group.

    Class options: those of :class:`Cog`, and ``group_name`` and ``group_description``.
    """

    __cog_group_name__: ClassVar[str]
    __cog_group_description__: ClassVar[str]
    _group: app_commands.Group

    def __init_subclass__(
        cls, *, group_name: str | None = None, group_description: str | None = None, **options: Any
    ) -> None:
        super().__init_subclass__(**options)
        cls.__cog_group_name__ = cls.__cog_name__.lower() if group_name is None else group_name
        cls.__cog_group_description__ = shorten(group_description or cls.__cog_description__)

    def __new__(cls, *args: Any, **kwargs: Any) -> Self:
        self = super().__new__(cls, *args, **kwargs)
        group = app_commands.Group(name=cls.__cog_group_name__, description=cls.__cog_group_description__)
        group.module = cls.__module__
        group.binding = self
        group.default_permissions = getattr(cls, "__app_command_permissions__", None)
        group._room_ids = getattr(cls, "__app_command_rooms__", None)
        hybrids = [slash for command in self.__cog_commands__ if (slash := slash_command_of(command))]
        for slash in (*self.__cog_app_commands__, *hybrids):
            group.add_command(slash)
        self._group = group
        return self

    @property
    def app_command(self) -> app_commands.Group:
        """The group of the slash commands."""
        return self._group

    def _tree_commands(self) -> list[app_commands.Command | app_commands.Group]:
        return [self._group] if self._group.commands else []
