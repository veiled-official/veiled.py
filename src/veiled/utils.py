from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Final

__all__ = ("MISSING", "VEILED_EPOCH", "setup_logging", "snowflake_time", "time_snowflake")

VEILED_EPOCH: Final = 1420070400000


class _Missing:
    def __bool__(self) -> bool:
        return False

    def __repr__(self) -> str:
        return "..."


MISSING: Any = _Missing()


def snowflake_time(id: int, /) -> datetime:
    """Return the UTC creation time that a Veiled ID holds."""
    return datetime.fromtimestamp(((id >> 22) + VEILED_EPOCH) / 1000, tz=UTC)


def time_snowflake(dt: datetime, /, *, high: bool = False) -> int:
    """Return the lowest ID of a moment, or the highest one when ``high`` is true."""
    milliseconds = int(dt.timestamp() * 1000 - VEILED_EPOCH)
    return (milliseconds << 22) + (2**22 - 1 if high else 0)


def setup_logging(
    *,
    handler: logging.Handler = MISSING,
    formatter: logging.Formatter = MISSING,
    level: int = MISSING,
    root: bool = True,
) -> None:
    """Send library logs to a handler. :meth:`Client.run` calls this function."""
    handler = handler or logging.StreamHandler()
    handler.setFormatter(
        formatter
        or logging.Formatter("[{asctime}] [{levelname:<8}] {name}: {message}", "%Y-%m-%d %H:%M:%S", style="{")
    )
    logger = logging.getLogger() if root else logging.getLogger("veiled")
    logger.setLevel(logging.INFO if level is MISSING else level)
    logger.addHandler(handler)
