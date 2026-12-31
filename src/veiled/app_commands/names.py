from __future__ import annotations

import inspect
import unicodedata

LOWERCASE = frozenset(("Ll", "Lm", "Lo", "Nd", "Nl", "No"))
EVERY_CASE = LOWERCASE | {"Lu", "Lt"}
APOSTROPHE = "\u02bc"
MAX_NAME = 32
MAX_DESCRIPTION = 100


def check_name(name: str) -> str:
    """Return the name of a slash command or an option if Veiled accepts it."""
    if not _fits(name, LOWERCASE, f"_-{APOSTROPHE}"):
        raise ValueError(
            f"{name!r} is not a command name. Use 1 to 32 lowercase letters, digits, underscores or hyphens."
        )
    return name


def check_menu_name(name: str) -> str:
    """Return the name of a context menu if Veiled accepts it."""
    if not _fits(name, EVERY_CASE, f"_-{APOSTROPHE} "):
        raise ValueError(f"{name!r} is not a context menu name. Use 1 to 32 letters, digits, spaces, _ or -.")
    return name


def check_description(text: str) -> str:
    if not 1 <= len(text) <= MAX_DESCRIPTION:
        raise ValueError(f"A description has 1 to {MAX_DESCRIPTION} characters: {text!r}")
    return text


def summary_of(source: object) -> str:
    """Return the first paragraph of a docstring, or ``…``."""
    return shorten(inspect.getdoc(source) or "")


def shorten(text: str) -> str:
    """Return the first paragraph of a text, or ``…`` if it is empty."""
    line = " ".join(text.strip().split("\n\n", 1)[0].split())
    return (line if len(line) <= MAX_DESCRIPTION else f"{line[: MAX_DESCRIPTION - 1]}…") or "…"


def _fits(name: object, categories: frozenset[str], extra: str) -> bool:
    return (
        isinstance(name, str)
        and 1 <= len(name) <= MAX_NAME
        and all(char in extra or unicodedata.category(char) in categories for char in name)
    )
