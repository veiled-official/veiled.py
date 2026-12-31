from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
from typing import BinaryIO

__all__ = ("File",)

_SPOILER = "SPOILER_"


class File:
    """A file to send. ``fp`` is a path, the bytes, or an open binary file.

    The library opens a path when it sends the message. It reads an open file from its current position and
    does not close it. One ``File`` can go out more than once.
    """

    def __init__(
        self,
        fp: str | os.PathLike[str] | bytes | BinaryIO | io.BufferedIOBase,
        filename: str | None = None,
        *,
        spoiler: bool = False,
        description: str | None = None,
    ) -> None:
        if isinstance(fp, io.TextIOBase):
            raise TypeError("Open the file in binary mode.")
        self.fp = fp
        self._start = None if isinstance(fp, (str, os.PathLike, bytes)) else fp.tell()
        name = filename or _default_name(fp)
        self.spoiler = spoiler or name.startswith(_SPOILER)
        self._name = name.removeprefix(_SPOILER)
        self.description = description

    @property
    def filename(self) -> str:
        """The name that Veiled receives. A spoiler has the prefix ``SPOILER_``."""
        return f"{_SPOILER}{self._name}" if self.spoiler else self._name

    @property
    def uri(self) -> str:
        """The address to show this file in an embed of the same message."""
        return f"attachment://{self.filename}"

    async def read(self) -> bytes:
        """Return the content."""
        if isinstance(self.fp, bytes):
            return self.fp
        return await asyncio.to_thread(self._read)

    def _read(self) -> bytes:
        if isinstance(self.fp, (str, os.PathLike)):
            return Path(self.fp).read_bytes()
        assert not isinstance(self.fp, bytes)
        self.fp.seek(self._start or 0)
        return self.fp.read()

    def __repr__(self) -> str:
        return f"<File filename={self.filename!r}>"


def _default_name(fp: object) -> str:
    if isinstance(fp, (str, os.PathLike)):
        return Path(fp).name
    name = getattr(fp, "name", None)
    return Path(name).name if isinstance(name, str) else "file.bin"
