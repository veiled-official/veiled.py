from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Generic, Self, TypeVar

from ...enums import InteractionType
from ...errors import ClientException, UnsupportedFeature
from ...http import Route
from ...message import Message
from ...messageable import Messageable
from .deferral import Deferral
from .view import StringView

if TYPE_CHECKING:
    from ...interactions import Interaction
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
        interaction: Interaction[BotT] | None = None,
    ) -> None:
        self.message = message
        self.bot = bot
        self.view = view
        self.prefix = prefix
        self.command = command
        self.invoked_with = invoked_with
        self.interaction = interaction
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
        self._option_values: dict[str, Any] | None = None

    @classmethod
    def from_interaction(cls, interaction: Interaction[BotT], /) -> Self:
        """Create the context of a slash command.

        ``message`` does not exist on Veiled. It holds only the user, the lane and the time.
        """
        if interaction.type is not InteractionType.application_command:
            raise ValueError("Only an application command has a context.")
        message = Message(
            state=interaction._state,
            lane=interaction.lane,
            data={"id": interaction.id},
            author=interaction.user,
        )
        return cls(
            message=message, bot=interaction.client, view=StringView(""), prefix="/", interaction=interaction
        )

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
    def _direct(self) -> bool:
        return self.lane._direct

    @property
    def _target(self) -> Messageable:
        return self.lane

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

    async def defer(self, *, ephemeral: bool = False) -> None:
        """Defer the answer of a slash command. A text command needs no deferral, so nothing happens."""
        if self.interaction is not None:
            await self.interaction.response.defer(ephemeral=ephemeral)

    def typing(self, *, ephemeral: bool = False) -> Any:
        """Show that the bot types. For a slash command, defer the answer instead."""
        if self.interaction is None or self.interaction.is_expired():
            return super().typing()
        return Deferral(self.interaction, ephemeral=ephemeral)

    async def send(self, content: object = None, *, ephemeral: bool = False, **options: Any) -> Any:
        """Send a message, or answer the slash command. The options are those of :meth:`Messageable.send`.

        ``ephemeral`` works only for a slash command. A text command sends a normal message.
        ``allowed_mentions``, ``reference`` and ``mention_author`` work only for a text command.
        """
        interaction = self.interaction
        if interaction is None:
            return await super().send(content, **options)
        if interaction.is_expired():
            if ephemeral:
                raise ClientException("The interaction expired, so a private message is no longer possible.")
            return await super().send(content, **options)
        for name in ("allowed_mentions", "reference", "mention_author"):
            if options.pop(name, None) is not None:
                raise UnsupportedFeature(f"Veiled does not support {name} in an answer to a slash command.")
        if interaction.response.is_done():
            return await interaction.followup.send(content, ephemeral=ephemeral, **options)
        answer = await interaction.response.send_message(content, ephemeral=ephemeral, **options)
        return answer.resource

    async def reply(self, content: object = None, **options: Any) -> Any:
        """Reply to the message, or answer the slash command. The options are those of :meth:`send`."""
        if self.interaction is not None:
            return await self.send(content, **options)
        options.pop("ephemeral", None)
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
