from __future__ import annotations

from collections import OrderedDict

REMEMBERED_IDS = 10_000


class RecentIds:
    """Remembers the latest IDs."""

    def __init__(self) -> None:
        self._ids: OrderedDict[int, None] = OrderedDict()

    def add(self, item: int) -> bool:
        """Remember an ID. Return whether it is new."""
        if item in self._ids:
            return False
        self._ids[item] = None
        if len(self._ids) > REMEMBERED_IDS:
            self._ids.popitem(last=False)
        return True

    def __contains__(self, item: int) -> bool:
        return item in self._ids
