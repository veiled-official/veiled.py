from __future__ import annotations

from .object import Object
from .payload import Payload, optional_str, read_id, read_str

__all__ = ("ClientUser", "User")


class User(Object):
    """A Veiled user."""

    def __init__(self, data: Payload) -> None:
        super().__init__(read_id(data, "id"))
        self.name = read_str(data, "username")
        self.global_name = optional_str(data, "displayName")
        self.bot = data.get("isBot") is True

    @property
    def display_name(self) -> str:
        """The name that Veiled shows for the user."""
        return self.global_name or self.name

    @property
    def mention(self) -> str:
        """The text that mentions the user."""
        return f"<@{self.id}>"

    def __str__(self) -> str:
        return self.name


class ClientUser(User):
    """The user of the logged-in bot."""
