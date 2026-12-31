from __future__ import annotations

from .object import Object
from .payload import Payload, optional_str, read_id, read_str

__all__ = ("AppInfo",)


class AppInfo(Object):
    """The application that owns the bot."""

    def __init__(self, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self.name = read_str(data, "name")
        self.description = optional_str(data, "description") or ""
