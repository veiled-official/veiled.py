from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable, Coroutine, Iterator, Sequence
from types import TracebackType
from typing import TYPE_CHECKING, Any, ClassVar, Self, TypeVar

from yarl import URL

from . import utils
from .application import AppInfo
from .dispatcher import EventDispatcher, Handler
from .errors import ClientException
from .events import assert_supported_event
from .http import HTTPClient, Route, normalize_token
from .intents import Intents
from .invite import Invite
from .lane import Lane
from .member import Status
from .mentions import AllowedMentions
from .message import Message
from .payload import optional_id, read_object
from .presence import Activity, presence_body
from .room import Room
from .session import Session, fetch_identity
from .sharding import Shard
from .state import ConnectionState, InteractionEvents, RoomCache
from .user import ClientUser, User
from .utils import MISSING
from .webhook import Webhook

if TYPE_CHECKING:
    from .ui.dynamic import DynamicItem
    from .ui.view import MessageView

__all__ = ("Client",)

_log = logging.getLogger(__name__)

CoroT = TypeVar("CoroT", bound=Callable[..., Coroutine[Any, Any, Any]])


class Client:
    """A connection to Veiled for one bot.

    Parameters
    ----------
    intents:
        The event groups that the bot receives.
    shard_id, shard_count:
        The shard that this client runs. The client caches only the rooms of its shard.
    api_url, gateway_url:
        Addresses for a server other than ``api.veiled.lol``.
    request_timeout:
        The time limit of one API request, in seconds.
    max_ratelimit_timeout:
        The longest rate limit wait, in seconds. A longer wait raises :exc:`RateLimited`. ``None`` removes
        the limit.
    max_messages:
        The number of messages in the cache. ``None`` turns the cache off. Then events such as
        ``on_message_edit`` do not arrive, but the ``on_raw_`` events do.
    allowed_mentions:
        The default limits for the mentions in every sent message.
    """

    _extra_events: ClassVar[frozenset[str]] = frozenset()

    def __init__(
        self,
        *,
        intents: Intents,
        shard_id: int | None = None,
        shard_count: int | None = None,
        api_url: str = "https://api.veiled.lol",
        gateway_url: str | None = None,
        request_timeout: float = 15.0,
        max_ratelimit_timeout: float | None = 60.0,
        max_messages: int | None = 1000,
        allowed_mentions: AllowedMentions | None = None,
    ) -> None:
        if not isinstance(intents, Intents):
            raise TypeError(f"intents must be an Intents object, not {type(intents).__name__}.")
        if intents.value & ~Intents.all().value:
            raise ValueError("intents contains bits that Veiled does not know.")
        if gateway_url is not None and URL(gateway_url).scheme not in ("http", "https", "ws", "wss"):
            raise ValueError("gateway_url must be an HTTP or WebSocket URL.")
        if (shard_id is None) != (shard_count is None):
            raise TypeError("Pass shard_id and shard_count together.")
        self._intents = Intents(intents.value)
        self._shard = Shard(shard_id or 0, 1 if shard_count is None else shard_count)
        self._gateway_url = gateway_url
        self._http = HTTPClient(api_url, timeout=request_timeout, max_ratelimit_timeout=max_ratelimit_timeout)
        self._state = ConnectionState(
            self._http, max_messages=max_messages or 0, allowed_mentions=allowed_mentions
        )
        self._cache = RoomCache(self._state, self._shard.id)
        self._interactions = InteractionEvents(self, self._state, self._cache)
        self._events = EventDispatcher(self._report_error)
        self._ready = asyncio.Event()
        self._application: AppInfo | None = None
        self._session: Session | None = None
        self._logging_in = False
        self._connection: asyncio.Task[None] | None = None
        self._closing: asyncio.Task[None] | None = None

    @property
    def user(self) -> ClientUser | None:
        """The bot user, or ``None`` before login."""
        return self._state.user

    @property
    def application(self) -> AppInfo | None:
        """The application of the bot, or ``None`` before login."""
        return self._application

    @property
    def application_id(self) -> int | None:
        """The application ID, or ``None`` before login."""
        return self._application.id if self._application else None

    @property
    def intents(self) -> Intents:
        """A copy of the intents of the client."""
        return Intents(self._intents.value)

    @property
    def shard_id(self) -> int:
        """The ID of the shard."""
        return self._shard.id

    @property
    def shard_count(self) -> int:
        """The total number of shards."""
        return self._shard.count

    @property
    def rooms(self) -> Sequence[Room]:
        """The rooms of this shard that the bot is installed in."""
        return list(self._cache.rooms.values())

    def get_room(self, id: int, /) -> Room | None:
        """Return a cached room."""
        return self._cache.rooms.get(id)

    def get_lane(self, id: int, /) -> Lane | None:
        """Return a cached lane from any room."""
        return self._cache.get_lane(id)

    def get_all_lanes(self) -> Iterator[Lane]:
        """Iterate over every cached lane."""
        return (lane for room in self.rooms for lane in room.lanes)

    @property
    def cached_messages(self) -> Sequence[Message]:
        """The messages in the cache, oldest first."""
        return self._state.messages.all()

    @property
    def allowed_mentions(self) -> AllowedMentions | None:
        """The default limits for the mentions in every sent message."""
        return self._state.allowed_mentions

    def get_user(self, id: int, /) -> User | None:
        """Return a user that the client knows, for example the author of a received message."""
        return self._state.users.get(id)

    async def fetch_user(self, id: int, /) -> User:
        """Load a user. An unknown ID raises :exc:`NotFound`."""
        return await self._state.users.fetch(id)

    async def fetch_invite(self, code: str, /) -> Invite:
        """Load an invite by its code or its address."""
        code = code.rstrip("/").rpartition("/")[2]
        answer = await self._http.request(Route("GET", "/invites/{code}", code=code))
        data = {**read_object(answer, "invite"), "code": code}
        details = data.get("Room")
        room_id = optional_id(details, "id") if isinstance(details, dict) else None
        return Invite(self._state, data, self.get_room(room_id or 0))

    async def fetch_webhook(self, id: int, /) -> Webhook:
        """Load a webhook. The bot needs the ``manage_webhooks`` permission."""
        answer = await self._http.request(Route("GET", "/webhooks/{webhook_id}", webhook_id=id))
        data = read_object(answer, "webhook")
        lane = self.get_lane(optional_id(data, "laneId") or 0)
        return Webhook(self._state, data, room=lane.room if lane else None)

    async def change_presence(
        self, *, activity: Activity | None = None, status: Status | None = None
    ) -> None:
        """Change the status and the activity of the bot. An option that you leave out goes to its default."""
        await self._http.request(Route("PATCH", "/bots/@me/presence"), json=presence_body(activity, status))

    @property
    def persistent_views(self) -> Sequence[MessageView]:
        """The views that have no timeout and whose items all have their own ``custom_id``."""
        return self._state.views.persistent()

    def add_view(self, view: MessageView, *, message_id: int | None = None) -> None:
        """Handle the components of messages that the bot sent before a restart.

        The view needs ``timeout=None`` and a ``custom_id`` for every item. Without ``message_id`` it handles
        its items in every message.
        """
        if not getattr(view, "_is_message_view", False):
            raise TypeError(f"Pass a View or a LayoutView, not {type(view).__name__}.")
        if not view.is_persistent():
            raise ValueError("A persistent view needs timeout=None and a custom_id for every item.")
        if view.is_finished():
            raise ValueError("The view already stopped.")
        self._state.views.add_persistent(view, message_id)

    def add_dynamic_items(self, *items: type[DynamicItem[Any]]) -> None:
        """Register the classes of dynamic items."""
        for item in items:
            if not hasattr(item, "template"):
                raise TypeError(f"{item!r} is not a DynamicItem class with a template.")
        self._state.views.add_dynamic(*items)

    def remove_dynamic_items(self, *items: type[DynamicItem[Any]]) -> None:
        """Remove the classes of dynamic items."""
        self._state.views.remove_dynamic(*items)

    def is_ready(self) -> bool:
        """Return whether the first room load is complete."""
        return self._ready.is_set()

    def is_closed(self) -> bool:
        """Return whether the client is closed."""
        return self._closing is not None

    async def wait_until_ready(self) -> None:
        """Wait until the first room load is complete."""
        await self._ready.wait()

    def event(self, coro: CoroT, /) -> CoroT:
        """Register a coroutine function as an event handler. Its name must start with ``on_``."""
        name = getattr(coro, "__name__", "")
        if not inspect.iscoroutinefunction(coro):
            raise TypeError("An event handler must be a coroutine function.")
        if not name.startswith("on_"):
            raise ClientException(f"The name of an event handler must start with on_, not {name!r}.")
        assert_supported_event(name.removeprefix("on_"), self._extra_events)
        setattr(self, name, coro)
        return coro

    def dispatch(self, event: str, /, *args: object) -> None:
        """Dispatch an event to its handler and to :meth:`wait_for`."""
        self._dispatch(event, *args)

    def wait_for(
        self, event: str, /, *, check: Callable[..., bool] | None = None, timeout: float | None = None
    ) -> Coroutine[Any, Any, Any]:
        """Wait for the next event that passes ``check``.

        The result is ``None``, the only event argument, or a tuple of the arguments. A :exc:`TimeoutError`
        means that no event arrived in ``timeout`` seconds.
        """
        if event.startswith("on_"):
            raise ClientException(f"Use {event.removeprefix('on_')!r}, without the on_ prefix.")
        assert_supported_event(event, self._extra_events)
        return self._events.wait_for(event, check, timeout)

    async def on_error(self, event_method: str, /, *args: object, **kwargs: object) -> None:
        """Handle an exception from an event handler. The default logs the traceback."""
        _log.exception("Ignoring exception in %s", event_method)

    async def setup_hook(self) -> None:
        """Run setup after login and before the gateway connects. Override this method."""

    async def login(self, token: str) -> None:
        """Check the token, load the bot identity and call :meth:`setup_hook`."""
        for name in dir(self):
            if name.startswith("on_"):
                assert_supported_event(name.removeprefix("on_"), self._extra_events)
        secret = normalize_token(token)
        if self.is_closed():
            raise ClientException("This client is closed. Create a new client.")
        if self._logging_in:
            raise ClientException("This client is already logged in.")
        self._logging_in = True
        self._http.open(secret)
        identity = await fetch_identity(self._http)
        self._state.user = ClientUser(self._state, read_object(identity, "user"))
        self._application = AppInfo(read_object(identity, "application"))
        self._session = Session(
            state=self._state,
            token=secret,
            intents=self._intents.value,
            shard=self._shard,
            cache=self._cache,
            interactions=self._interactions,
            gateway_url=self._gateway_url,
            dispatch=self._dispatch,
            on_ready=self._ready.set,
        )
        await self.setup_hook()

    async def connect(self, *, reconnect: bool = True) -> None:
        """Connect to the gateway and stay connected until the client closes."""
        if self._session is None:
            raise ClientException("Call login() before connect().")
        if self._connection is not None:
            raise ClientException("This client is already connected.")
        if self.is_closed():
            return
        self._connection = asyncio.create_task(self._session.run(reconnect=reconnect))
        try:
            await self._connection
        except asyncio.CancelledError:
            if not self.is_closed() or _is_cancelling():
                raise

    async def start(self, token: str, *, reconnect: bool = True) -> None:
        """Call :meth:`login`, then :meth:`connect`."""
        await self.login(token)
        await self.connect(reconnect=reconnect)

    async def close(self) -> None:
        """Close the gateway connection and the HTTP session. Running handlers continue."""
        if self._closing is None:
            self._closing = asyncio.create_task(self._close())
        await asyncio.shield(self._closing)

    def run(
        self,
        token: str,
        *,
        reconnect: bool = True,
        log_handler: logging.Handler | None = MISSING,
        log_formatter: logging.Formatter = MISSING,
        log_level: int = MISSING,
        root_logger: bool = False,
    ) -> None:
        """Start the bot and block until it stops. This call also sets up logging.

        Pass ``log_handler=None`` to keep your own logging setup.
        """

        async def runner() -> None:
            async with self:
                await self.start(token, reconnect=reconnect)

        if log_handler is not None:
            utils.setup_logging(
                handler=log_handler, formatter=log_formatter, level=log_level, root=root_logger
            )
        try:
            asyncio.run(runner())
        except KeyboardInterrupt:
            return

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        await self.close()

    async def _close(self) -> None:
        if self._connection is not None:
            self._connection.cancel()
            await asyncio.wait({self._connection})
        await self._state.close()
        await self._http.close()

    async def _report_error(self, event_method: str, *args: object) -> None:
        await self.on_error(event_method, *args)

    def _dispatch(self, event: str, /, *args: object) -> list[asyncio.Task[None]]:
        return self._events.dispatch(event, self._handlers(event), *args)

    def _handlers(self, event: str) -> list[Handler]:
        handler = getattr(self, f"on_{event}", None)
        return [] if handler is None else [handler]


def _is_cancelling() -> bool:
    task = asyncio.current_task()
    return task is not None and task.cancelling() > 0
