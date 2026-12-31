from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Self

from .object import Object

__all__ = ("AllowedMentions",)


class AllowedMentions:
    """Limits who a message can notify.

    ``everyone`` and ``replied_user`` take a ``bool``. ``users`` and ``roles`` take a ``bool`` or a list of
    objects with an ID. ``None`` keeps the default of the client, or allows the mention when there is none.
    """

    def __init__(
        self,
        *,
        everyone: bool | None = None,
        users: bool | Sequence[Object] | None = None,
        roles: bool | Sequence[Object] | None = None,
        replied_user: bool | None = None,
    ) -> None:
        self.everyone = everyone
        self.users = users
        self.roles = roles
        self.replied_user = replied_user

    @classmethod
    def all(cls) -> Self:
        """Allow every mention."""
        return cls(everyone=True, users=True, roles=True, replied_user=True)

    @classmethod
    def none(cls) -> Self:
        """Allow no mention."""
        return cls(everyone=False, users=False, roles=False, replied_user=False)

    def merge(self, other: AllowedMentions) -> AllowedMentions:
        """Return a copy in which every value that ``other`` sets replaces the value of this object."""
        changes = {name: value for name, value in vars(other).items() if value is not None}
        return AllowedMentions(**{**vars(self), **changes})

    def to_dict(self) -> dict[str, Any]:
        """Return the limits in the format of the Veiled API."""
        data: dict[str, Any] = {"parse": [], "replied_user": self.replied_user is not False}
        if self.everyone is not False:
            data["parse"].append("everyone")
        for name, allowed in (("users", self.users), ("roles", self.roles)):
            if allowed is None or allowed is True:
                data["parse"].append(name)
            elif allowed is not False:
                data[name] = [str(item.id) for item in allowed]
        return data

    def __repr__(self) -> str:
        values = " ".join(f"{name}={value}" for name, value in vars(self).items())
        return f"<AllowedMentions {values}>"
