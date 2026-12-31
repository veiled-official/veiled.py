from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Protocol, TypeAlias, TypeVar

from ..payload import Payload, read_id

Emission: TypeAlias = tuple[str, tuple[object, ...]]


class _Synced(Protocol):
    id: int

    def _update(self, data: Payload) -> None: ...


T = TypeVar("T", bound=_Synced)


def update_item(item: T, data: Payload) -> tuple[T, bool]:
    before = copy.copy(item)
    item._update(data)
    return before, vars(before) != vars(item)


def sync_items(
    name: str, items: dict[int, T], received: list[Payload], create: Callable[[Payload], T]
) -> list[Emission]:
    """Make ``items`` match the server and return the create, update and delete events."""
    emissions: list[Emission] = []
    gone = dict(items)
    for data in received:
        item_id = read_id(data, "id")
        current = gone.pop(item_id, None)
        created = create(data)
        if current is None:
            items[item_id] = created
            emissions.append((f"{name}_create", (created,)))
        elif type(current) is not type(created):
            items[item_id] = created
            emissions.append((f"{name}_update", (current, created)))
        else:
            before, changed = update_item(current, data)
            if changed:
                emissions.append((f"{name}_update", (before, current)))
    for item_id, item in gone.items():
        del items[item_id]
        emissions.append((f"{name}_delete", (item,)))
    return emissions
