from __future__ import annotations

import asyncio

from ..errors import HTTPException
from ..http import HTTPClient, Route
from ..payload import Payload, read_id, read_objects
from ..room_parts.members import read_member_rows
from ..sharding import Shard
from .cache import RoomCache, RoomSnapshot
from .sync import Emission

CONCURRENT_ROOMS = 10


class RoomLoader:
    """Reads rooms from the API into the cache, one change at a time."""

    def __init__(self, http: HTTPClient, cache: RoomCache, shard: Shard, *, with_members: bool) -> None:
        self._http = http
        self._cache = cache
        self._shard = shard
        self._with_members = with_members
        self._lock = asyncio.Lock()

    async def load_all(self) -> list[Emission]:
        async with self._lock:
            rooms = await self._fetch_rooms()
            slots = asyncio.Semaphore(CONCURRENT_ROOMS)
            try:
                async with asyncio.TaskGroup() as group:
                    tasks = [group.create_task(self._fetch_snapshot(data, slots)) for data in rooms]
            except ExceptionGroup as failures:
                raise failures.exceptions[0] from None
            return self._cache.replace([snapshot for task in tasks if (snapshot := task.result())])

    async def add_room(self, room_id: int) -> list[Emission]:
        async with self._lock:
            if room_id in self._cache.rooms or not self._shard.owns(room_id):
                return []
            data = await self._fetch_room(room_id)
            snapshot = data and await self._fetch_snapshot(data, asyncio.Semaphore())
            return self._cache.store(snapshot) if snapshot else []

    async def refresh_room(self, room_id: int) -> list[Emission]:
        async with self._lock:
            room = self._cache.rooms.get(room_id)
            data = await self._fetch_room(room_id) if room else None
            return self._cache.update(room, data) if room and data else []

    async def remove_room(self, room_id: int) -> list[Emission]:
        async with self._lock:
            return self._cache.remove(room_id)

    async def refresh_lanes(self, room_id: int) -> list[Emission]:
        async with self._lock:
            room = self._cache.rooms.get(room_id)
            lanes = await self._fetch(room_id, "lanes") if room else None
            return self._cache.sync_lanes(room, lanes) if room and lanes is not None else []

    async def refresh_roles(self, room_id: int) -> list[Emission]:
        async with self._lock:
            room = self._cache.rooms.get(room_id)
            roles = await self._fetch(room_id, "roles") if room else None
            return self._cache.sync_roles(room, roles) if room and roles is not None else []

    async def _fetch_rooms(self) -> list[Payload]:
        rooms = read_objects(await self._http.request(Route("GET", "/bots/@me/rooms")), "rooms")
        return [data for data in rooms if self._shard.owns(read_id(data, "id"))]

    async def _fetch_room(self, room_id: int) -> Payload | None:
        return next((data for data in await self._fetch_rooms() if read_id(data, "id") == room_id), None)

    async def _fetch_snapshot(self, data: Payload, slots: asyncio.Semaphore) -> RoomSnapshot | None:
        room_id = read_id(data, "id")
        async with slots:
            lanes = await self._fetch(room_id, "lanes")
            roles = await self._fetch(room_id, "roles") if lanes is not None else None
            if lanes is None or roles is None:
                return None
            members = await self._fetch_members(room_id) if self._with_members else []
        return RoomSnapshot(data, lanes, roles, members)

    async def _fetch_members(self, room_id: int) -> list[Payload]:
        return [row async for row in read_member_rows(self._http, room_id)]

    async def _fetch(self, room_id: int, kind: str) -> list[Payload] | None:
        try:
            body = await self._http.request(Route("GET", f"/rooms/{{room_id}}/{kind}", room_id=room_id))
        except HTTPException as error:
            if _lost_access(error):
                return None
            raise
        return read_objects(body, kind)


def _lost_access(error: HTTPException) -> bool:
    return error.status in (403, 404) or (error.status == 400 and error.text.startswith("Access denied"))
