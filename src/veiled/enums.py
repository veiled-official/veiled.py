from __future__ import annotations

from enum import Enum

__all__ = (
    "AppCommandOptionType",
    "AppCommandType",
    "ButtonStyle",
    "ComponentType",
    "InteractionResponseType",
    "InteractionType",
    "SeparatorSpacing",
    "TextStyle",
)


class InteractionType(Enum):
    """What the user did."""

    application_command = 2
    component = 3
    autocomplete = 4
    modal_submit = 5


class InteractionResponseType(Enum):
    """How the bot answered an interaction."""

    lane_message = 4
    deferred_lane_message = 5
    deferred_message_update = 6
    message_update = 7
    autocomplete_result = 8
    modal = 9


class ComponentType(Enum):
    """The type of a component."""

    action_row = 1
    button = 2
    string_select = 3
    select = 3
    text_input = 4
    user_select = 5
    role_select = 6
    mentionable_select = 7
    lane_select = 8
    section = 9
    text_display = 10
    thumbnail = 11
    media_gallery = 12
    file = 13
    separator = 14
    container = 17
    label = 18


class ButtonStyle(Enum):
    """The look of a button."""

    primary = 1
    secondary = 2
    success = 3
    danger = 4
    link = 5
    blurple = 1
    grey = 2
    gray = 2
    green = 3
    red = 4
    url = 5


class TextStyle(Enum):
    """The size of a text input."""

    short = 1
    paragraph = 2
    long = 2


class SeparatorSpacing(Enum):
    """The space around a separator."""

    small = 1
    large = 2


class AppCommandType(Enum):
    """Where a user starts an application command."""

    chat_input = 1
    user = 2
    message = 3


class AppCommandOptionType(Enum):
    """The type of an application command option."""

    subcommand = 1
    subcommand_group = 2
    string = 3
    integer = 4
    boolean = 5
    user = 6
    lane = 7
    role = 8
    mentionable = 9
    number = 10
    attachment = 11
