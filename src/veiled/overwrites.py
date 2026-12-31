from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, Self

from .member import Member
from .object import Object
from .payload import Payload, read_id, read_permissions, read_str
from .permissions import Permissions
from .role import Role
from .user import User

if TYPE_CHECKING:
    from .room import Room

__all__ = ("PermissionOverwrite",)


class PermissionOverwrite:
    """The permissions that a lane changes for a role or a member.

    Each permission is ``True`` (allow), ``False`` (deny) or ``None`` (no change).
    """

    def __init__(self, **permissions: bool | None) -> None:
        self._values: dict[str, bool] = {}
        self.update(**permissions)

    @classmethod
    def from_pair(cls, allow: Permissions, deny: Permissions) -> Self:
        """Create an overwrite from the allowed and the denied permissions."""
        allowed = {name: True for name, enabled in allow if enabled}
        return cls(**{**allowed, **{name: False for name, enabled in deny if enabled}})

    def pair(self) -> tuple[Permissions, Permissions]:
        """Return the allowed and the denied permissions."""
        allow = Permissions(**{name: True for name, value in self._values.items() if value})
        return allow, Permissions(**{name: True for name, value in self._values.items() if not value})

    def update(self, **permissions: bool | None) -> None:
        """Set several permissions by name."""
        for name, value in permissions.items():
            setattr(self, name, value)

    def is_empty(self) -> bool:
        """Return whether the overwrite changes nothing."""
        return not self._values

    def to_dict(self) -> Payload:
        """Return the overwrite in the format of the Veiled API."""
        allow, deny = self.pair()
        return {"allow": str(allow.value), "deny": str(deny.value)}

    def __getattr__(self, name: str) -> bool | None:
        if name not in Permissions.FLAGS:
            raise AttributeError(f"Veiled has no permission {name!r}.")
        return self._values.get(name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "_values":
            super().__setattr__(name, value)
        elif name not in Permissions.FLAGS:
            raise TypeError(f"Unknown permission: {name}.")
        elif value is None:
            self._values.pop(name, None)
        elif isinstance(value, bool):
            self._values[name] = value
        else:
            raise TypeError(f"{name} must be True, False or None.")

    def __iter__(self) -> Iterator[tuple[str, bool | None]]:
        return ((name, self._values.get(name)) for name in Permissions.FLAGS)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, PermissionOverwrite) and other._values == self._values

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"<PermissionOverwrite {self._values}>"


def target_type(target: Object) -> str:
    if isinstance(target, Role):
        return "role"
    if isinstance(target, User):
        return "member"
    raise TypeError(f"The target of an overwrite must be a Role or a User, not {type(target).__name__}.")


def new_overwrites(overwrites: dict[Role | User, PermissionOverwrite], type_key: str) -> list[Payload]:
    """Return overwrites for a lane. Veiled names the type differently in a new lane and in an edit."""
    return [
        {"targetId": str(target.id), type_key: target_type(target), **overwrite.to_dict()}
        for target, overwrite in overwrites.items()
    ]


def read_overwrite(room: Room, data: Payload) -> tuple[Role | Member | Object, PermissionOverwrite]:
    target_id = read_id(data, "targetId")
    is_role = read_str(data, "targetType") == "role"
    known = room.get_role(target_id) if is_role else room.get_member(target_id)
    overwrite = PermissionOverwrite.from_pair(read_permissions(data, "allow"), read_permissions(data, "deny"))
    return known or Object(target_id), overwrite
