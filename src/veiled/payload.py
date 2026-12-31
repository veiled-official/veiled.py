from __future__ import annotations

from typing import Any, TypeAlias

from .errors import InvalidData
from .permissions import Permissions

Payload: TypeAlias = dict[str, Any]


def read_object(source: object, key: str) -> Payload:
    value = source.get(key) if isinstance(source, dict) else None
    if not isinstance(value, dict):
        raise _malformed(key)
    return value


def read_objects(source: object, key: str) -> list[Payload]:
    value = source.get(key) if isinstance(source, dict) else None
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise _malformed(key)
    return value


def read_str(source: Payload, key: str) -> str:
    value = source.get(key)
    if not isinstance(value, str):
        raise _malformed(key)
    return value


def optional_str(source: Payload, key: str) -> str | None:
    value = source.get(key)
    return value if isinstance(value, str) else None


def read_id(source: Payload, key: str) -> int:
    value = source.get(key)
    if not isinstance(value, str) or not (value.isascii() and value.isdigit()):
        raise _malformed(key)
    return int(value)


def optional_id(source: Payload, key: str) -> int | None:
    return None if source.get(key) is None else read_id(source, key)


def read_thread_id(message: Payload) -> int | None:
    """Return the thread that holds a message. An event about the first message of a thread names it too."""
    return None if "threadName" in message else optional_id(message, "threadId")


def read_int(source: Payload, key: str, default: int = 0) -> int:
    value = source.get(key)
    return value if isinstance(value, int) else default


def optional_int(source: Payload, key: str) -> int | None:
    value = source.get(key)
    return value if isinstance(value, int) else None


def read_permissions(source: Payload, key: str) -> Permissions:
    return Permissions(read_id(source, key))


def _malformed(key: str) -> InvalidData:
    return InvalidData(f'Veiled sent data with a missing or malformed "{key}" field.')
