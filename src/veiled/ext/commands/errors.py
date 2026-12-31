from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ...errors import ClientException, VeiledException

if TYPE_CHECKING:
    from ...app_commands import AppCommandError
    from .cooldowns import BucketType, Cooldown
    from .flags import Flag
    from .parameters import Parameter

__all__ = (
    "ArgumentParsingError",
    "BadArgument",
    "BadBoolArgument",
    "BadColorArgument",
    "BadColourArgument",
    "BadFlagArgument",
    "BadInviteArgument",
    "BadLiteralArgument",
    "BadUnionArgument",
    "BotMissingAnyRole",
    "BotMissingPermissions",
    "BotMissingRole",
    "CheckAnyFailure",
    "CheckFailure",
    "CommandError",
    "CommandInvokeError",
    "CommandNotFound",
    "CommandOnCooldown",
    "CommandRegistrationError",
    "ConversionError",
    "DisabledCommand",
    "ExpectedClosingQuoteError",
    "ExtensionAlreadyLoaded",
    "ExtensionError",
    "ExtensionFailed",
    "ExtensionNotFound",
    "ExtensionNotLoaded",
    "FlagError",
    "HybridCommandError",
    "InvalidEndOfQuotedStringError",
    "LaneNotFound",
    "MaxConcurrencyReached",
    "MemberNotFound",
    "MessageNotFound",
    "MissingAnyRole",
    "MissingFlagArgument",
    "MissingPermissions",
    "MissingRequiredArgument",
    "MissingRequiredAttachment",
    "MissingRequiredFlag",
    "MissingRole",
    "NSFWLaneRequired",
    "NoEntryPointError",
    "NoPrivateMessage",
    "NotOwner",
    "ObjectNotFound",
    "PartialEmojiConversionFailure",
    "PrivateMessageOnly",
    "RangeError",
    "RoleNotFound",
    "RoomNotFound",
    "ThreadNotFound",
    "TooManyArguments",
    "TooManyFlags",
    "UnexpectedQuoteError",
    "UserInputError",
    "UserNotFound",
)


class CommandError(VeiledException):
    """Base class of the errors that reach ``on_command_error``.

    Mentions of ``@everyone`` and ``@here`` in the text do not notify anybody.
    """

    def __init__(self, message: str | None = None, *args: Any) -> None:
        if message is None:
            super().__init__(*args)
        else:
            super().__init__(
                message.replace("@everyone", "@\u200beveryone").replace("@here", "@\u200bhere"), *args
            )


class CommandNotFound(CommandError):
    """A message starts with the prefix, but no command has that name."""


class DisabledCommand(CommandError):
    """The command is disabled."""


class CommandInvokeError(CommandError):
    """The command raised an exception. ``original`` holds it."""

    def __init__(self, error: Exception) -> None:
        self.original = error
        super().__init__(f"Command raised an exception: {type(error).__name__}: {error}")


class HybridCommandError(CommandError):
    """The slash command of a hybrid command failed before the callback. ``original`` holds the error."""

    def __init__(self, original: AppCommandError) -> None:
        self.original = original
        super().__init__(f"Hybrid command raised an error: {type(original).__name__}: {original}")


class ConversionError(CommandError):
    """A converter raised an exception that is not a :exc:`CommandError`. ``original`` holds it."""

    def __init__(self, converter: Any, original: Exception) -> None:
        self.converter = converter
        self.original = original
        super().__init__(f"{_name(converter)} raised an exception: {type(original).__name__}: {original}")


class CommandOnCooldown(CommandError):
    """The command is on cooldown. ``retry_after`` is the wait in seconds."""

    def __init__(self, cooldown: Cooldown, retry_after: float, type: BucketType) -> None:
        self.cooldown = cooldown
        self.retry_after = retry_after
        self.type = type
        super().__init__(f"You are on cooldown. Try again in {retry_after:.2f}s")


class MaxConcurrencyReached(CommandError):
    """The command already runs as often as :func:`max_concurrency` allows."""

    def __init__(self, number: int, per: BucketType) -> None:
        self.number = number
        self.per = per
        scope = "globally" if per.name == "default" else f"per {per.name}"
        times = "time" if number == 1 else "times"
        super().__init__(
            f"Too many people are using this command. It can only be used {number} {times} {scope}."
        )


class UserInputError(CommandError):
    """Base class of the errors in what the user typed."""


class MissingRequiredArgument(UserInputError):
    """The user left out a required argument. ``param`` is the parameter."""

    def __init__(self, param: Parameter) -> None:
        self.param = param
        super().__init__(f"{param.displayed_name or param.name} is a required argument that is missing.")


class MissingRequiredAttachment(UserInputError):
    """The message has no file for a required parameter. ``param`` is the parameter."""

    def __init__(self, param: Parameter) -> None:
        self.param = param
        super().__init__(
            f"{param.displayed_name or param.name} is a required argument that is missing an attachment."
        )


class TooManyArguments(UserInputError):
    """The user typed too many arguments and ``ignore_extra`` is false."""


class ArgumentParsingError(UserInputError):
    """The library could not split the arguments."""


class UnexpectedQuoteError(ArgumentParsingError):
    """A quote is inside an unquoted argument."""

    def __init__(self, quote: str) -> None:
        self.quote = quote
        super().__init__(f"Unexpected quote mark, {quote!r}, in non-quoted string")


class InvalidEndOfQuotedStringError(ArgumentParsingError):
    """A closing quote is not followed by a space."""

    def __init__(self, char: str) -> None:
        self.char = char
        super().__init__(f"Expected space after closing quotation but received {char!r}")


class ExpectedClosingQuoteError(ArgumentParsingError):
    """A quoted argument has no closing quote."""

    def __init__(self, close_quote: str) -> None:
        self.close_quote = close_quote
        super().__init__(f"Expected closing {close_quote}.")


class BadArgument(UserInputError):
    """An argument could not be converted."""


class BadUnionArgument(UserInputError):
    """An argument fits none of the types of a union."""

    def __init__(self, param: Parameter, converters: Sequence[Any], errors: list[CommandError]) -> None:
        self.param = param
        self.converters = tuple(converters)
        self.errors = errors
        names = _any_of([_name(converter) for converter in converters])
        super().__init__(f'Could not convert "{param.displayed_name or param.name}" into {names}.')


class BadLiteralArgument(UserInputError):
    """An argument is not one of the values of a ``Literal``."""

    def __init__(
        self, param: Parameter, literals: Sequence[Any], errors: list[CommandError], argument: str = ""
    ) -> None:
        self.param = param
        self.literals = tuple(literals)
        self.errors = errors
        self.argument = argument
        names = _any_of([repr(literal) for literal in literals])
        super().__init__(
            f'Could not convert "{param.displayed_name or param.name}" into the literal {names}.'
        )


class RangeError(BadArgument):
    """A value is outside a :class:`Range`."""

    def __init__(self, value: float | str, minimum: float | None, maximum: float | None) -> None:
        self.value = value
        self.minimum = minimum
        self.maximum = maximum
        label = f"length {len(value)}" if isinstance(value, str) else str(value)
        if minimum is None:
            limits = f"no more than {maximum}"
        elif maximum is None:
            limits = f"no less than {minimum}"
        else:
            limits = f"between {minimum} and {maximum}"
        super().__init__(f"value must be {limits} but received {label}")


class _NotFoundArgument(BadArgument):
    _text = "{!r} not found."

    def __init__(self, argument: str) -> None:
        self.argument = argument
        super().__init__(self._text.format(argument))


class ObjectNotFound(_NotFoundArgument):
    """The argument is not an ID or a mention."""

    _text = "{!r} does not follow a valid ID or mention format."


class BadInviteArgument(_NotFoundArgument):
    """The invite does not exist or expired."""

    _text = "Invite {!r} is invalid or expired."


class MemberNotFound(_NotFoundArgument):
    """No member of the room matches the argument."""

    _text = "Member {!r} not found."


class ThreadNotFound(_NotFoundArgument):
    """No thread of the room matches the argument."""

    _text = "Thread {!r} not found."


class UserNotFound(_NotFoundArgument):
    """No user matches the argument."""

    _text = "User {!r} not found."


class MessageNotFound(_NotFoundArgument):
    """No message matches the argument."""

    _text = "Message {!r} not found."


class LaneNotFound(_NotFoundArgument):
    """No lane matches the argument."""

    _text = "Lane {!r} not found."


class RoomNotFound(_NotFoundArgument):
    """No room matches the argument."""

    _text = "Room {!r} not found."


class RoleNotFound(_NotFoundArgument):
    """No role matches the argument."""

    _text = "Role {!r} not found."


class BadColorArgument(_NotFoundArgument):
    """The argument is not a color."""

    _text = "Color {!r} is invalid."


BadColourArgument = BadColorArgument


class PartialEmojiConversionFailure(_NotFoundArgument):
    """The argument is not a custom emoji."""

    _text = "Couldn't convert {!r} to PartialEmoji."


class BadBoolArgument(_NotFoundArgument):
    """The argument is not a yes or a no."""

    _text = "{!r} is not a recognised boolean option"


class FlagError(BadArgument):
    """Base class of the errors of a :class:`FlagConverter`."""


class BadFlagArgument(FlagError):
    """The value of a flag could not be converted."""

    def __init__(self, flag: Flag, argument: str, original: Exception) -> None:
        self.flag = flag
        self.argument = argument
        self.original = original
        super().__init__(f"Could not convert to {_name(flag.annotation)!r} for flag {flag.name!r}")


class MissingFlagArgument(FlagError):
    """A flag has no value."""

    def __init__(self, flag: Flag) -> None:
        self.flag = flag
        super().__init__(f"Flag {flag.name!r} does not have an argument")


class MissingRequiredFlag(FlagError):
    """A required flag is missing."""

    def __init__(self, flag: Flag) -> None:
        self.flag = flag
        super().__init__(f"Flag {flag.name!r} is required and missing")


class TooManyFlags(FlagError):
    """A flag has too many values."""

    def __init__(self, flag: Flag, values: list[str]) -> None:
        self.flag = flag
        self.values = values
        super().__init__(f"Too many flag values, expected {flag.max_args} but received {len(values)}.")


class CheckFailure(CommandError):
    """A check of the command failed."""


class CheckAnyFailure(CheckFailure):
    """Every check in :func:`check_any` failed."""

    def __init__(self, checks: list[Any], errors: list[CheckFailure]) -> None:
        self.checks = checks
        self.errors = errors
        super().__init__("You do not have permission to run this command.")


class NoPrivateMessage(CheckFailure):
    """The command works only in a room."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or "This command cannot be used in private messages.")


class PrivateMessageOnly(CheckFailure):
    """The command works only in a direct message."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or "This command can only be used in private messages.")


class NotOwner(CheckFailure):
    """The user does not own the bot."""


class NSFWLaneRequired(CheckFailure):
    """The command works only in an age-restricted lane."""

    def __init__(self, lane: Any) -> None:
        self.lane = lane
        super().__init__(f"Lane '{lane}' needs to be NSFW for this command to work.")


class MissingPermissions(CheckFailure):
    """The user lacks permissions. ``missing_permissions`` holds their names."""

    _who = "You are missing"

    def __init__(self, missing_permissions: list[str], *args: Any) -> None:
        self.missing_permissions = missing_permissions
        names = _all_of([name.replace("_", " ").title() for name in missing_permissions])
        super().__init__(f"{self._who} {names} permission(s) to run this command.", *args)


class BotMissingPermissions(MissingPermissions):
    """The bot lacks permissions. ``missing_permissions`` holds their names."""

    _who = "Bot requires"


class _MissingRoles(CheckFailure):
    _who = "You are missing"

    def _text(self, roles: Sequence[int | str]) -> str:
        return f"{self._who} {_any_of([repr(role) for role in roles])} to run this command."


class MissingRole(_MissingRoles):
    """The user lacks a role. ``missing_role`` is its name or ID."""

    def __init__(self, missing_role: int | str) -> None:
        self.missing_role = missing_role
        super().__init__(self._text([missing_role]))


class BotMissingRole(MissingRole):
    """The bot lacks a role. ``missing_role`` is its name or ID."""

    _who = "Bot is missing"


class MissingAnyRole(_MissingRoles):
    """The user has none of the roles. ``missing_roles`` holds their names or IDs."""

    def __init__(self, missing_roles: Sequence[int | str]) -> None:
        self.missing_roles = list(missing_roles)
        super().__init__(self._text(self.missing_roles))


class BotMissingAnyRole(MissingAnyRole):
    """The bot has none of the roles. ``missing_roles`` holds their names or IDs."""

    _who = "Bot is missing"


class CommandRegistrationError(ClientException):
    """The bot already has a command or an alias with that name."""

    def __init__(self, name: str, *, alias_conflict: bool = False) -> None:
        self.name = name
        self.alias_conflict = alias_conflict
        kind = "alias" if alias_conflict else "command"
        super().__init__(f"The {kind} {name} is already an existing command or alias.")


class ExtensionError(VeiledException):
    """Base class of the extension errors. ``name`` is the name of the extension."""

    def __init__(self, message: str | None = None, *args: Any, name: str) -> None:
        self.name = name
        super().__init__(message or f"Extension {name!r} had an error.", *args)


class ExtensionAlreadyLoaded(ExtensionError):
    """The extension is already loaded."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Extension {name!r} is already loaded.", name=name)


class ExtensionNotLoaded(ExtensionError):
    """The extension is not loaded."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Extension {name!r} has not been loaded.", name=name)


class NoEntryPointError(ExtensionError):
    """The extension has no ``setup`` coroutine function."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Extension {name!r} has no 'setup' coroutine function.", name=name)


class ExtensionFailed(ExtensionError):
    """The extension raised an exception while it loaded. ``original`` holds it."""

    def __init__(self, name: str, original: Exception) -> None:
        self.original = original
        super().__init__(
            f"Extension {name!r} raised an error: {type(original).__name__}: {original}", name=name
        )


class ExtensionNotFound(ExtensionError):
    """Python did not find the extension."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Extension {name!r} could not be loaded.", name=name)


def _name(converter: Any) -> str:
    return getattr(converter, "__name__", None) or type(converter).__name__


def _all_of(names: Sequence[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else "".join(names)


def _any_of(names: Sequence[str]) -> str:
    return " or ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else "".join(names)
