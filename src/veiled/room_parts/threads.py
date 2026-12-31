from __future__ import annotations

from ..errors import NotFound
from ..http import Route
from ..payload import read_object
from ..thread import Thread, read_thread
from .base import RoomPart


class RoomThreads(RoomPart):
    """The threads of a room."""

    _threads: dict[int, Thread]

    @property
    def threads(self) -> list[Thread]:
        """The active threads that the client knows, from events and from requests."""
        return [thread for thread in self._threads.values() if not thread.archived]

    def get_thread(self, thread_id: int, /) -> Thread | None:
        """Return a cached thread."""
        return self._threads.get(thread_id)

    async def fetch_thread(self, thread_id: int, /) -> Thread:
        """Load a thread of the room."""
        route = Route("GET", "/threads/{thread_id}", thread_id=thread_id)
        data = read_object(await self._state.http.request(route), "thread")
        if read_object(data, "Lane").get("roomId") not in (None, str(self.id)):
            raise NotFound(404, f"The room has no thread {thread_id}.")
        return read_thread(self._state, data, room=self._self)
