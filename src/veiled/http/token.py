from __future__ import annotations

import re

from ..errors import LoginFailure

_TOKEN = re.compile(r"[a-z0-9]{8,64}\.[A-Za-z0-9_-]{20,128}")


def normalize_token(token: str) -> str:
    if not isinstance(token, str):
        raise TypeError(f"The token must be a str, not {type(token).__name__}.")
    value = re.sub(r"^Bot\s+", "", token.strip(), flags=re.IGNORECASE)
    if not _TOKEN.fullmatch(value):
        raise LoginFailure(
            "The bot token is malformed. Copy the complete token from the Veiled developer portal."
        )
    return value
