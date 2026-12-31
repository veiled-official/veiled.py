from __future__ import annotations

import sys

import aiohttp
from yarl import URL

from .._version import __version__
from ..errors import ClientException, RequestFailed, RequestTimeout
from .ratelimit import RateLimiter
from .response import parse_body, to_error
from .route import Route

_PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
_USER_AGENT = f"veiled.py/{__version__} Python/{_PYTHON} aiohttp/{aiohttp.__version__}"


class HTTPClient:
    """Sends authenticated requests to the Veiled API."""

    def __init__(self, api_url: str, *, timeout: float, max_ratelimit_timeout: float | None) -> None:
        self.api_url = _base_url(api_url)
        self._timeout = timeout
        self._limiter = RateLimiter(max_ratelimit_timeout)
        self._session: aiohttp.ClientSession | None = None
        self._headers: dict[str, str] = {}

    def open(self, token: str) -> None:
        self._session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=self._timeout),
            cookie_jar=aiohttp.DummyCookieJar(),
        )
        self._headers = {"Authorization": f"Bot {token}", "User-Agent": _USER_AGENT}

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()

    async def request(self, route: Route, *, json: object = None) -> object:
        return await self._limiter.run(route, lambda: self._attempt(route, json))

    async def _attempt(self, route: Route, json: object) -> object:
        if self._session is None or self._session.closed:
            raise ClientException("The client is not logged in.")
        url = self.api_url.joinpath("api/v1", route.path.lstrip("/"), encoded=True)
        try:
            async with self._session.request(
                route.method, url, json=json, headers=self._headers, allow_redirects=False
            ) as response:
                body = parse_body(await response.read())
        except TimeoutError as error:
            raise RequestTimeout(
                f"{route.key} timed out after {self._timeout:g} seconds. Veiled may have processed it."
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
