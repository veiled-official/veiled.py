from __future__ import annotations

from enum import Enum

from .member import Status
from .payload import Payload

__all__ = ("Activity", "ActivityType", "Game", "Streaming")


class ActivityType(Enum):
    """The type of an activity."""

    playing = "PLAYING"
    streaming = "STREAMING"
    listening = "LISTENING"
    watching = "WATCHING"
    competing = "COMPETING"


class Activity:
    """What the bot does, for example ``Activity(type=ActivityType.watching, name="the lanes")``."""

    def __init__(
        self, *, name: str, type: ActivityType = ActivityType.playing, url: str | None = None
    ) -> None:
        self.name = name
        self.type = ActivityType(type)
        self.url = url

    def to_dict(self) -> Payload:
        """Return the activity in the format of the Veiled API."""
        body = {"name": self.name, "type": self.type.value}
        return body if self.url is None else {**body, "url": self.url}

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Activity) and other.to_dict() == self.to_dict()

    def __hash__(self) -> int:
        return hash((self.name, self.type, self.url))

    def __str__(self) -> str:
        return self.name

    def __repr__(self) -> str:
        return f"<{type(self).__name__} type={self.type.name} name={self.name!r}>"


class Game(Activity):
    """The activity "Playing"."""

    def __init__(self, name: str) -> None:
        super().__init__(name=name)


class Streaming(Activity):
    """The activity "Streaming"."""

    def __init__(self, *, name: str, url: str) -> None:
        super().__init__(name=name, type=ActivityType.streaming, url=url)


def presence_body(activity: Activity | None, status: Status | None) -> Payload:
    if activity is not None and not isinstance(activity, Activity):
        raise TypeError("activity must be an Activity, a Game or a Streaming object.")
    shown = Status.invisible if status is Status.offline else status or Status.online
    return {"status": shown.value, "activities": [activity.to_dict()] if activity else []}
