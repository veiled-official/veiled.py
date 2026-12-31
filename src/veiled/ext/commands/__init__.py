"""Commands that users start with a message."""

from typing import Any

from .bot import *
from .checks import *
from .cog import *
from .context import *
from .converter import *
from .cooldowns import *
from .core import *
from .errors import *
from .flags import *
from .groups import *
from .help import *
from .help_pages import *
from .model_converters import *
from .paginator import *
from .parameters import *

_RENAMED = {
    "bot_has_guild_permissions": "bot_has_room_permissions",
    "guild_only": "room_only",
    "has_guild_permissions": "has_room_permissions",
    "ChannelNotFound": "LaneNotFound",
    "GuildChannelConverter": "LaneConverter",
    "GuildConverter": "RoomConverter",
    "GuildNotFound": "RoomNotFound",
    "NSFWChannelRequired": "NSFWLaneRequired",
    "TextChannelConverter": "TextLaneConverter",
}
_MISSING = frozenset(
    (
        "AutoShardedBot",
        "GroupCog",
        "HybridCommand",
        "HybridGroup",
        "InviteConverter",
        "MemberConverter",
        "ThreadConverter",
        "dm_only",
        "hybrid_command",
        "hybrid_group",
    )
)


def __getattr__(name: str) -> Any:
    if name in _RENAMED:
        raise AttributeError(f"veiled.py has no commands.{name}. Use commands.{_RENAMED[name]}.")
    if name in _MISSING:
        raise AttributeError(f"This version of veiled.py does not support commands.{name}.")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
