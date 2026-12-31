from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from ...http import Route
from ...message import Message
from ...messageable import Messageable
from .view import StringView

if TYPE_CHECKING:
    from ...room import Room
    from ...user import ClientUser, User
    from .bot import Bot
    from .cog import Cog
    from .core import Command
    from .parameters import Parameter

__all__ = ("Context",)

BotT = TypeVar("BotT", bound="Bot")


class Context(Messageable, Generic[BotT]):
    """Describes how a command was started. It can send messages to the lane of the command."""

    def __init__(
        self,
        *,
        message: Message,
        bot: BotT,
        view: StringView,
        prefix: str | None = None,
        command: Command | None = None,
        invoked_with: str | None = None,
    ) -> None:
        self.message = message
        self.bot = bot
        self.view = view
        self.prefix = prefix
        self.command = command
        self.invoked_with = invoked_with
        self.invoked_parents: list[str] = []
        self.invoked_subcommand: Command | None = None
        self.subcommand_passed: str | None = None
        self.command_failed = False
        self.current_parameter: Parameter | None = None
        self.current_argument: str | None = None
        self.args: list[Any] = []
        self.kwargs: dict[str, Any] = {}
        self._state = message._state
        self._loaded: dict[str, Any] = {}

    @property
    def _lane_id(self) -> int:
        return self.lane._lane_id

    @property
    def _thread_id(self) -> int | None:
        return self.lane._thread_id

    @property
    def _room(self) -> Room | None:
        return self.message.room

    @property
    def valid(self) -> bool:
        """Whether the message starts a command."""
        return self.prefix is not None and self.command is not None

    @property
    def author(self) -> User:
        """The user who started the command."""
        return self.message.author

    @property
    def lane(self) -> Messageable:
        """The lane of the message."""
        return self.message.lane

    @property
    def room(self) -> Room | None:
        """The room of the message."""
        return self.message.room

    @property
    def me(self) -> ClientUser | None:
        """The bot user."""
        return self.bot.user

    @property
    def cog(self) -> Cog | None:
        """The cog of the command."""
        return self.command.cog if self.command else None

    @property
    def clean_prefix(self) -> str:
        """The prefix, with a mention of the bot shown as its name."""
        if self.prefix is None or self.me is None:
            return ""
        name = f"@{self.me.display_name}"
        return re.sub(rf"<@!?{self.me.id}>", lambda _: name, self.prefix)

    async def _load(self, route: Route) -> Any:
        """Load an answer once for all checks of this context."""
        if route.path not in self._loaded:
            self._loaded[route.path] = await self._state.http.request(route)
        return self._loaded[route.path]

    async def reply(self, content: object = None, **options: Any) -> Message:
        """Reply to the message. The options are those of :meth:`send`."""
        return await self.message.reply(content, **options)

    async def invoke(self, command: Command, /, *args: Any, **kwargs: Any) -> Any:
        """Call another command with converted arguments. Checks, cooldowns and hooks do not run."""
        return await command(self, *args, **kwargs)

    async def reinvoke(self, *, call_hooks: bool = False, restart: bool = True) -> None:
        """Run the command again without checks and cooldowns.

        ``restart`` starts at the outermost group again, not at the subcommand.
        """
        if self.command is None:
            raise ValueError("This context has no command.")
        saved = (self.view.index, self.view.previous, self.command, self.invoked_with)
        subcommand, passed, parents = self.invoked_subcommand, self.subcommand_passed, self.invoked_parents
        target = self.command
        if restart:
            target = self.command.root_parent or self.command
            self.view.index = len(self.prefix or "")
            self.view.previous = 0
            self.view.skip_ws()
            self.invoked_parents = []
            self.invoked_with = self.view.get_word()
        try:
            await target.reinvoke(self, call_hooks=call_hooks)
        finally:
            self.view.index, self.view.previous, self.command, self.invoked_with = saved
            self.invoked_subcommand, self.subcommand_passed, self.invoked_parents = (
                subcommand,
                passed,
                parents,
            )

    async def send_help(self, entity: Command | Cog | str | None = None, /) -> None:
        """Send the help of the bot, a command or a cog."""
        helper = self.bot.help_command
        if helper is not None:
            await helper._open(self).send_entity(entity)
