from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from .._version import __version__
from ..errors import ClientException, RequestFailed, RequestTimeout
from .ratelimit import RateLimiter
from .response import parse_body, to_error
from .route import Route

_PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
_USER_AGENT = f"veiled.py/{__version__} Python/{_PYTHON} aiohttp/{aiohttp.__version__}"
_FILE_TIMEOUT = aiohttp.ClientTimeout(total=300)


class HTTPClient:
    """Sends authenticated requests to the Veiled API."""

    def __init__(self, api_url: str, *, timeout: float, max_ratelimit_timeout: float | None) -> None:
        self.api_url = _base_url(api_url)
        self._timeout = timeout
        self._limiter = RateLimiter(max_ratelimit_timeout)
        self._session: aiohttp.ClientSession | None = None
        self._headers: dict[str, str] = {}

    def open(self, token: str) -> None:
        self._session = aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar())
        self._headers = {"Authorization": f"Bot {token}", "User-Agent": _USER_AGENT}

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()

    def resolve_url(self, url: str) -> str:
        return str(self.api_url.join(URL(url)))

    async def request(
        self,
        route: Route,
        *,
        json: object = None,
        query: Mapping[str, int | str] | None = None,
        form: Callable[[], aiohttp.FormData] | None = None,
        reason: str | None = None,
    ) -> object:
        """Send a request. ``reason`` goes to the audit log, on the routes that read the header."""
        clean_path = route.path.lstrip("/")
        if clean_path.startswith(("api/v1/", "api/v10/")):
            url = self.api_url.joinpath(clean_path, encoded=True).update_query(query)
        else:
            url = self.api_url.joinpath("api/v1", clean_path, encoded=True).update_query(query)

        headers = {} if reason is None else {"X-Audit-Log-Reason": quote(reason)}

        async def attempt() -> object:
            if form:
                return await self._attempt(route, url, headers, {"data": form()})
            if json is None:
                return await self._attempt(route, url, headers, {"skip_auto_headers": ("Content-Type",)})
            return await self._attempt(route, url, headers, {"json": json})

        return await self._limiter.run(route, attempt)

    async def download(self, url: str, *, authorize: bool = False) -> bytes:
        """Download a file. Only ``authorize`` sends the bot token, and only to the Veiled API."""
        if authorize and URL(url).origin() != self.api_url.origin():
            raise ClientException("The library sends the bot token only to the Veiled API.")
        options: dict[str, Any] = {"headers": self._headers, "allow_redirects": False} if authorize else {}
        try:
            async with self._open_session().get(url, timeout=_FILE_TIMEOUT, **options) as response:
                content = await response.read()
        except TimeoutError as error:
            raise RequestTimeout("The download timed out.") from error
        except (aiohttp.ClientError, OSError, ValueError) as error:
            raise RequestFailed(f"The download got no complete response: {type(error).__name__}") from error
        if response.status != 200:
            raise to_error(response.status, response.reason, None, None)
        return content

    def _open_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            raise ClientException("The client is not logged in.")
        return self._session

    async def _attempt(
        self, route: Route, url: URL, headers: dict[str, str], options: dict[str, Any]
    ) -> object:
        timeout = _FILE_TIMEOUT if "data" in options else aiohttp.ClientTimeout(total=self._timeout)
        try:
            async with self._open_session().request(
                route.method,
                url,
                headers={**self._headers, **headers},
                allow_redirects=False,
                timeout=timeout,
                **options,
            ) as response:
                body = parse_body(await response.read())
        except TimeoutError as error:
            raise RequestTimeout(
                f"{route.key} timed out after {timeout.total:g} seconds. Veiled may have processed it."
            ) from error
        except (aiohttp.ClientError, OSError) as error:
            raise RequestFailed(f"{route.key} got no complete response: {error}") from error
        if not 200 <= response.status < 300:
            raise to_error(response.status, response.reason, body, response.headers.get("Retry-After"))
        return body


def _base_url(value: str) -> URL:
    url = URL(value)
    if (
        url.scheme not in ("http", "https")
        or not url.host
        or url.user
        or url.password
        or url.query
        or url.fragment
    ):
        raise ValueError("api_url must be an HTTP or HTTPS URL without credentials, query or fragment.")
    return url
