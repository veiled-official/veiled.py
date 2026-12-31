from __future__ import annotations

import asyncio
import datetime
import logging
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from veiled import RequestFailed
from veiled.ext import tasks
from veiled.ext.tasks.schedule import DailyTimes

UTC = datetime.UTC


async def test_count_hooks_and_arguments() -> None:
    log: list[Any] = []

    @tasks.loop(seconds=0.01, count=3)
    async def work(name: str) -> None:
        log.append((name, work.current_loop))

    @work.before_loop
    async def before() -> None:
        log.append("before")

    @work.after_loop
    async def after() -> None:
        log.append(("after", work.current_loop, work.is_being_cancelled()))

    await work.start("a")
    assert log == ["before", ("a", 0), ("a", 1), ("a", 2), ("after", 3, False)]
    assert not work.is_running()
    assert not work.failed()
    assert work.next_iteration is None


async def test_loops_of_two_objects_are_separate() -> None:
    class Worker:
        def __init__(self) -> None:
            self.done = 0

        @tasks.loop(seconds=0.01)
        async def work(self) -> None:
            self.done += 1

    first, second = Worker(), Worker()
    task = first.work.start()
    with pytest.raises(RuntimeError, match="already"):
        first.work.start()
    assert not second.work.is_running()
    await asyncio.sleep(0.05)
    first.work.cancel()
    await asyncio.wait({task})
    assert first.done > 1
    assert second.done == 0


async def test_stop_ends_the_wait() -> None:
    @tasks.loop(hours=1)
    async def work() -> None:
        pass

    task = work.start()
    await asyncio.sleep(0.01)
    assert work.next_iteration is not None
    work.stop()
    await asyncio.wait_for(task, 1)


async def test_cancel_is_visible_in_after_loop() -> None:
    seen: list[bool] = []

    @tasks.loop(hours=1)
    async def work() -> None:
        pass

    @work.after_loop
    async def after() -> None:
        seen.append(work.is_being_cancelled())

    task = work.start()
    await asyncio.sleep(0.01)
    work.cancel()
    await asyncio.wait({task})
    assert seen == [True]


async def test_error_stops_the_loop(caplog: pytest.LogCaptureFixture) -> None:
    @tasks.loop(seconds=0)
    async def work() -> None:
        raise ValueError("broken")

    with caplog.at_level(logging.ERROR, "veiled"), pytest.raises(ValueError, match="broken"):
        await work.start()
    assert work.failed()
    assert "Unhandled exception" in caplog.text


async def test_network_errors_are_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veiled.gateway.backoff.Backoff.next_delay", lambda self: 0)
    calls = 0

    @tasks.loop(seconds=0, count=1)
    async def work() -> None:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RequestFailed("lost")

    await work.start()
    assert calls == 3
    calls = 0
    work.reconnect = False
    with pytest.raises(RequestFailed):
        await work.start()
    assert calls == 1


async def test_change_interval_and_restart() -> None:
    calls = 0

    @tasks.loop(hours=1)
    async def work() -> None:
        nonlocal calls
        calls += 1

    work.start()
    await asyncio.sleep(0.01)
    assert calls == 1
    work.change_interval(seconds=0.01)
    await asyncio.sleep(0.05)
    assert calls > 2
    assert work.seconds == 0.01
    old = work.get_task()
    work.restart()
    await asyncio.sleep(0.02)
    assert work.is_running()
    assert work.get_task() is not old
    work.stop()
    await asyncio.sleep(0.02)
    assert not work.is_running()


def test_daily_times() -> None:
    berlin = ZoneInfo("Europe/Berlin")
    schedule = DailyTimes.read([datetime.time(8, 30), datetime.time(8, 0, tzinfo=berlin)])
    now = datetime.datetime(2026, 12, 31, 6, 0, tzinfo=UTC)
    first = schedule.first(now)
    second = schedule.after(first, first)
    third = schedule.after(second, second)
    assert first == datetime.datetime(2026, 12, 31, 7, 0, tzinfo=UTC)
    assert second == datetime.datetime(2026, 12, 31, 8, 30, tzinfo=UTC)
    assert third == datetime.datetime(2027, 1, 1, 7, 0, tzinfo=UTC)


async def test_time_loop_waits_for_the_time() -> None:
    calls = 0
    soon = (datetime.datetime.now(UTC) + datetime.timedelta(seconds=0.1)).timetz()

    @tasks.loop(time=soon)
    async def work() -> None:
        nonlocal calls
        calls += 1

    work.start()
    await asyncio.sleep(0.03)
    assert calls == 0
    await asyncio.sleep(0.15)
    assert calls == 1
    assert work.time == [soon]
    work.cancel()


def test_wrong_options() -> None:
    async def work() -> None:
        pass

    with pytest.raises(TypeError, match="not both"):
        tasks.loop(seconds=1, time=datetime.time(1))
    with pytest.raises(ValueError, match="negative"):
        tasks.loop(seconds=-1)
    with pytest.raises(ValueError, match="count"):
        tasks.loop(count=0)(work)
    with pytest.raises(TypeError, match="coroutine"):
        tasks.loop()(lambda: None)  # type: ignore[type-var]
