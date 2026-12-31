"""Buttons, menus, layouts and forms."""

from typing import Any

from .action_row import *
from .button import *
from .dynamic import *
from .item import *
from .label import *
from .layout import *
from .modal import *
from .select import *
from .text_input import *
from .view import *

_RENAMED = {"ChannelSelect": "LaneSelect"}
_MISSING = frozenset(("Checkbox", "CheckboxGroup", "FileUpload", "RadioGroup"))


def __getattr__(name: str) -> Any:
    if name in _RENAMED:
        raise AttributeError(f"veiled.py has no ui.{name}. Use ui.{_RENAMED[name]}.")
    if name in _MISSING:
        raise AttributeError(f"Veiled does not support ui.{name}.")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
