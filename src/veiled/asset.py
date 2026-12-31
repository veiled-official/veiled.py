from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO

from yarl import URL

from .payload import Payload, optional_str

if TYPE_CHECKING:
    from .state.connection import ConnectionState

__all__ = ("Asset",)

_SITE = URL("https://veiled.lol")


class Downloadable:
    """Reads the file behind ``url``."""

    _state: ConnectionState
    url: str

    async def read(self) -> bytes:
        """Download the file. The request does not contain the bot token."""
        return await self._state.http.download(self.url)

    async def save(self, fp: str | os.PathLike[str] | BinaryIO) -> int:
        """Download the file to a path or an open binary file. Return the number of bytes."""
        content = await self.read()
        if isinstance(fp, (str, os.PathLike)):
            return await asyncio.to_thread(Path(fp).write_bytes, content)
        return fp.write(content)


class Asset(Downloadable):
    """An image such as an avatar or a room icon."""

    def __init__(self, state: ConnectionState, url: str) -> None:
        self._state = state
        self.url = url

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Asset) and other.url == self.url

    def __hash__(self) -> int:
        return hash(self.url)

    def __str__(self) -> str:
        return self.url

    def __repr__(self) -> str:
        return f"<Asset url={self.url!r}>"


def read_asset(state: ConnectionState, data: Payload, key: str) -> Asset | None:
    value = optional_str(data, key)
    return Asset(state, str(_SITE.join(URL(value)))) if value else None
