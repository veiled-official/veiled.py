from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence

from ..message import Message


class MessageCache:
    """The latest messages that arrived. A size of 0 turns the cache off."""

    def __init__(self, size: int) -> None:
        self._size = size
        self._messages: OrderedDict[int, Message] = OrderedDict()

    def get(self, message_id: int) -> Message | None:
        return self._messages.get(message_id)

    def add(self, message: Message) -> None:
        self._messages[message.id] = message
        if len(self._messages) > self._size:
            self._messages.popitem(last=False)

    def pop(self, message_id: int) -> Message | None:
        return self._messages.pop(message_id, None)

    def all(self) -> Sequence[Message]:
        return tuple(self._messages.values())
