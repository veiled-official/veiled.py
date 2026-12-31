from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .errors import UnsupportedFeature
from .http import Route
from .object import Object
from .payload import Payload, optional_id, read_id, read_objects, read_thread_id

if TYPE_CHECKING:
    from .http import HTTPClient

PAGE_SIZE = 100


@dataclass(frozen=True, slots=True)
class HistoryQuery:
    limit: int | None
    before: Object | None
    after: Object | None
    around: Object | None
    oldest_first: bool | None

    def __post_init__(self) -> None:
        for name in ("before", "after", "around"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, Object):
                raise UnsupportedFeature(f"{name} must be a message or an Object. Veiled takes no date here.")
        if self.around and (self.before or self.after):
            raise TypeError("Pass around without before and after.")
        if self.around and (self.limit is None or not 1 <= self.limit <= PAGE_SIZE):
            raise ValueError(f"With around, limit must be between 1 and {PAGE_SIZE}.")
        if self.oldest_first and not (self.after or self.around):
            raise UnsupportedFeature("Veiled reads the oldest messages first only with after or around.")

    @property
    def ascending(self) -> bool:
        return self.after is not None if self.oldest_first is None else self.oldest_first

    def is_past_end(self, message_id: int) -> bool:
        if self.ascending:
            return self.before is not None and message_id >= self.before.id
        return self.after is not None and message_id <= self.after.id


@dataclass(frozen=True, slots=True)
class _Page:
    messages: list[Payload]
    next: int | None


class HistoryReader:
    """Reads the messages of a lane, page by page. Messages in threads are left out."""

    def __init__(self, http: HTTPClient, lane_id: int, query: HistoryQuery) -> None:
        self._http = http
        self._route = Route("GET", "/lanes/{lane_id}/messages", lane_id=lane_id)
        self._query = query

    async def read(self) -> AsyncIterator[Payload]:
        query = self._query
        if query.around:
            for data in await self._read_around(query.around):
                yield data
            return
        left = float("inf") if query.limit is None else query.limit
        start = query.after if query.ascending else query.before
        page = await self._fetch(start.id if start else None, left) if left > 0 else _Page([], None)
        while True:
            inside = [data for data in page.messages if not query.is_past_end(read_id(data, "id"))]
            wanted = [data for data in inside if read_thread_id(data) is None]
            done = page.next is None or len(inside) < len(page.messages) or len(wanted) >= left
            following = None if done else await self._fetch(page.next, left - len(wanted))
            for data in wanted[: None if left == float("inf") else int(left)]:
                yield data
            left -= len(wanted)
            if following is None:
                return
            page = following

    async def _read_around(self, around: Object) -> list[Payload]:
        body = await self._http.request(
            self._route, query={"around": around.id, "limit": self._query.limit or 1}
        )
        messages = [data for data in read_objects(body, "messages") if read_thread_id(data) is None]
        return messages if self._query.ascending else messages[::-1]

    async def _fetch(self, cursor: int | None, left: float) -> _Page:
        name = "after" if self._query.ascending else "before"
        query = {"limit": int(min(left, PAGE_SIZE)), **({} if cursor is None else {name: cursor})}
        body = await self._http.request(self._route, query=query)
        assert isinstance(body, dict) or body is None
        messages = read_objects(body, "messages")
        more = body is not None and body.get("hasMoreAfter" if self._query.ascending else "hasMore") is True
        following = optional_id(body or {}, "nextAfter" if self._query.ascending else "nextBefore")
        return _Page(messages if self._query.ascending else messages[::-1], following if more else None)
