"""Slash commands and context menus."""

from typing import Any

from ..cooldown import Cooldown as Cooldown
from ..enums import AppCommandOptionType as AppCommandOptionType
from ..enums import AppCommandType as AppCommandType
from . import checks as checks
from .checks import check as check
from .choice import *
from .commands import *
from .context_menu import *
from .decorators import *
from .errors import *
from .groups import *
from .models import *
from .namespace import *
from .parameters import *
from .transformers import *
from .tree import *

_RENAMED = {"guild_only": "room_only", "guilds": "rooms"}
_MISSING = frozenset(
    (
        "AppCommandContext",
        "AppInstallationType",
        "Timestamp",
        "TranslationContext",
        "Translator",
        "allowed_contexts",
        "allowed_installs",
        "dm_only",
        "guild_install",
        "locale_str",
        "private_channel_only",
        "user_install",
    )
)


def __getattr__(name: str) -> Any:
    if name in _RENAMED:
        raise AttributeError(f"veiled.py has no app_commands.{name}. Use app_commands.{_RENAMED[name]}.")
    if name in _MISSING:
        raise AttributeError(f"This version of veiled.py does not support app_commands.{name}.")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
