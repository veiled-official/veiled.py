from __future__ import annotations

from typing import Any

from .color import Color
from .payload import Payload
from .permissions import Permissions
from .utils import MISSING


def role_body(
    *,
    name: str = MISSING,
    permissions: Permissions = MISSING,
    color: Color | int = MISSING,
    colour: Color | int = MISSING,
    hoist: bool = MISSING,
    mentionable: bool = MISSING,
    display_icon: str | None = MISSING,
) -> Payload:
    """Build the part that a new role and an edit have in common. ``MISSING`` leaves an option out."""
    if color is not MISSING and colour is not MISSING:
        raise TypeError("Pass color or colour, not both.")
    shade = colour if color is MISSING else color
    body: dict[str, Any] = {
        "name": name,
        "permissions": permissions if permissions is MISSING else str(permissions.value),
        "color": shade.value if isinstance(shade, Color) else shade,
        "hoist": hoist,
        "isMentionable": mentionable,
        "unicodeEmoji": display_icon,
    }
    return {key: value for key, value in body.items() if value is not MISSING}
