from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

import pytest

import veiled
from veiled.http import HTTPClient, Route

from .conftest import eventually
from .support.fake_veiled import TOKEN, FakeVeiled, Reply

SEND = Route("POST", "/lanes/{lane_id}/messages", lane_id=5)
SENT = "POST /lanes/5/messages"


@pytest.fixture
async def http(server: FakeVeiled) -> AsyncIterator[HTTPClient]:
    client = HTTPClient(server.url, timeout=0.3, max_ratelimit_timeout=1)
    client.open(TOKEN)
    yield client
    await client.close()


async def test_request_waits_for_retry_after(server: FakeVeiled, http: HTTPClient) -> None:
    server.reply(SENT, {"id": "1"})
    server.reply_once(
        SENT, {"error": "Slow down", "statusCode": 429}, status=429, headers={"Retry-After": "0.2"}
    )
    clock = asyncio.get_running_loop().time
    started = clock()
    assert await http.request(SEND, json={"content": "hi"}) == {"id": "1"}
    assert clock() - started >= 0.2
    assert [request.body for request in server.requests] == [{"content": "hi"}] * 2


async def test_limit_holds_back_the_next_request_on_the_route(server: FakeVeiled, http: HTTPClient) -> None:
    server.reply(SENT, {})
    server.reply_once(SENT, {}, status=429, headers={"Retry-After": "0.2"})
    first = asyncio.create_task(http.request(SEND))
    await eventually(lambda: server.requests)
    second = asyncio.create_task(http.request(SEND))
    await asyncio.sleep(0.1)
    assert len(server.requests) == 1
    await asyncio.gather(first, second)
    assert len(server.requests) == 3


async def test_long_retry_after_raises(server: FakeVeiled, http: HTTPClient) -> None:
    server.reply(SENT, {"error": "Slow down"}, status=429, headers={"Retry-After": "30"})
    with pytest.raises(veiled.RateLimited) as caught:
        await http.request(SEND)
    assert caught.value.retry_after == 30
    assert len(server.requests) == 1


@pytest.mark.parametrize("retry_after", ["", "soon", "nan", "-1"])
async def test_429_without_a_usable_wait_raises(
    server: FakeVeiled, http: HTTPClient, retry_after: str
) -> None:
    server.reply(SENT, {"error": "Slow down"}, status=429, headers={"Retry-After": retry_after})
    with pytest.raises(veiled.HTTPException, match="Slow down"):
        await http.request(SEND)
    assert len(server.requests) == 1


async def test_repeated_429_ends(server: FakeVeiled, http: HTTPClient) -> None:
    server.reply(SENT, {"error": "Slow down"}, status=429, headers={"Retry-After": "0"})
    with pytest.raises(veiled.HTTPException) as caught:
        await http.request(SEND)
    assert caught.value.status == 429
    assert len(server.requests) == 6


async def test_timed_out_post_is_not_sent_again(server: FakeVeiled, http: HTTPClient) -> None:
    release = asyncio.Event()
    server.reply(SENT, {}, wait=release)
    with pytest.raises(veiled.RequestTimeout, match="may have processed") as caught:
        await http.request(SEND)
    assert isinstance(caught.value, TimeoutError)
    await asyncio.sleep(0.4)
    release.set()
    assert server.routes() == [SENT]


async def test_server_error_is_not_sent_again(server: FakeVeiled, http: HTTPClient) -> None:
    server.reply(SENT, {"error": "Broken"}, status=500)
    with pytest.raises(veiled.VeiledServerError, match="Broken"):
        await http.request(SEND)
    assert server.routes() == [SENT]


@pytest.mark.parametrize(
    ("status", "error"), [(400, veiled.HTTPException), (403, veiled.Forbidden), (404, veiled.NotFound)]
)
async def test_error_classes(
    server: FakeVeiled, http: HTTPClient, status: int, error: type[veiled.HTTPException]
) -> None:
    server.reply(SENT, {"error": "No", "code": "SOME_CODE"}, status=status)
    with pytest.raises(error) as caught:
        await http.request(SEND)
    assert (type(caught.value), caught.value.status, caught.value.code) == (error, status, "SOME_CODE")


async def test_redirect_does_not_receive_the_token(server: FakeVeiled, http: HTTPClient) -> None:
    server.reply(SENT, {}, status=302, headers={"Location": f"{server.url}/api/v1/other"})
    with pytest.raises(veiled.HTTPException) as caught:
        await http.request(SEND)
    assert caught.value.status == 302
    assert server.routes() == [SENT]


async def test_posts_keep_their_order_and_gets_run_together(server: FakeVeiled, http: HTTPClient) -> None:
    release = asyncio.Event()
    server.replies[SENT] = [Reply({}, wait=release), Reply({})]
    posts = [asyncio.create_task(http.request(SEND, json=number)) for number in range(3)]
    await eventually(lambda: server.requests)
    server.reply("GET /thing", {})
    await asyncio.gather(*(http.request(Route("GET", "/thing")) for _ in range(2)))
    assert server.routes() == [SENT, "GET /thing", "GET /thing"]
    release.set()
    await asyncio.gather(*posts)
    assert [request.body for request in server.requests if request.route == SENT] == [0, 1, 2]


async def test_lost_connection_and_closed_client(server: FakeVeiled, http: HTTPClient) -> None:
    await server.stop()
    with pytest.raises(veiled.RequestFailed):
        await http.request(SEND)
    await http.close()
    with pytest.raises(veiled.ClientException, match="logged in"):
        await http.request(SEND)


async def test_token_stays_out_of_logs_and_errors(
    server: FakeVeiled, http: HTTPClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    server.reply(SENT, {"error": "No"}, status=400)
    with pytest.raises(veiled.HTTPException) as caught:
        await http.request(SEND)
    error: BaseException | None = caught.value
    while error is not None:
        assert TOKEN not in f"{error!r} {vars(error)}"
        error = error.__cause__ or error.__context__
    assert TOKEN not in caplog.text


@pytest.mark.parametrize("url", ["ftp://x.test", "https://user:pw@x.test", "https://x.test?a=1", "nonsense"])
def test_unusable_api_url(url: str) -> None:
    with pytest.raises(ValueError, match="api_url"):
        HTTPClient(url, timeout=1, max_ratelimit_timeout=None)
