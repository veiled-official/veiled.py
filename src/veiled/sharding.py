from __future__ import annotations

from dataclasses import dataclass

MAX_SHARDS = 1024


@dataclass(frozen=True, slots=True)
class Shard:
    id: int
    count: int

    def __post_init__(self) -> None:
        if not 1 <= self.count <= MAX_SHARDS or not 0 <= self.id < self.count:
            raise ValueError(f"A shard must satisfy 0 <= shard_id < shard_count <= {MAX_SHARDS}.")

    def owns(self, room_id: int) -> bool:
        return (room_id >> 22) % self.count == self.id
