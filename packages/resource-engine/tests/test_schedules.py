"""Scheduled jobs: ``at=`` and ``cron=``, their slots, and once per slot across workers."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from resource_engine import jobs as jobs_module
from resource_engine.errors import ConfigurationError
from resource_engine.jobs import JobRunner
from resource_engine.schedules import Cron, at
from resource_engine.testing import InMemoryLocks

MADRID = ZoneInfo("Europe/Madrid")


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def local(slot: datetime, tz=MADRID) -> str:
    return slot.astimezone(tz).strftime("%Y-%m-%d %H:%M")


# ------------------------------------------------------------------ parsing


def test_fields_lists_ranges_steps_and_names():
    cron = Cron.parse("*/20 9-17/4 1,15 jan-mar mon-fri")
    assert cron.times == tuple((h, m) for h in (9, 13, 17) for m in (0, 20, 40))
    assert cron.days_of_month == {1, 15}
    assert cron.months == {1, 2, 3}
    assert cron.days_of_week == {1, 2, 3, 4, 5}
    assert Cron.parse("0 0 * * 7").days_of_week == {0}  # 7 is Sunday too
    assert Cron.parse("30 6/6 * * *").times == ((6, 30), (12, 30), (18, 30))


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("0 7 * *", "needs 5 fields"),
        ("60 7 * * *", "minute field: 60 is outside 0-59"),
        ("0 24 * * *", "hour field: 24 is outside 0-23"),
        ("0 7 0 * *", "day of month field: 0 is outside 1-31"),
        ("0 7 * foo *", "month field: 'foo' is not a number"),
        ("0 7 * * fri-mon", "day of week field: range 'fri-mon' goes backwards"),
        ("*/0 * * * *", "minute field: step '0' must be positive"),
        ("0,,5 * * * *", "minute field: empty item"),
    ],
)
def test_bad_expressions_name_the_field(expression, message):
    with pytest.raises(ConfigurationError, match=message):
        Cron.parse(expression)


@pytest.mark.parametrize("value", ["7:00pm", "24:00", "07:60", "7", "07:5"])
def test_at_needs_times_of_day(value):
    with pytest.raises(ConfigurationError, match="not a time of day"):
        at(value)


def test_unknown_time_zones_are_refused():
    with pytest.raises(ConfigurationError, match="Unknown time zone"):
        at("07:00", "Europe/Atlantis")


def test_describe():
    assert at(["19:00", "07:00"], "Europe/Madrid").describe() == "at 07:00, 19:00 (Europe/Madrid)"
    assert Cron.parse("5 * * * *").describe() == "cron 5 * * * * (UTC)"


# ------------------------------------------------------------------ slots


def test_next_after_is_strictly_later():
    cron = at("07:00")
    assert cron.next_after(utc("2026-12-07T06:59:59")) == utc("2026-12-07T07:00")
    assert cron.next_after(utc("2026-12-07T07:00")) == utc("2026-12-08T07:00")


def test_month_and_year_ends_and_leap_days():
    assert Cron.parse("0 0 31 * *").next_after(utc("2026-04-01T00:00")) == utc("2026-05-31T00:00")
    assert Cron.parse("0 0 1 1 *").next_after(utc("2026-12-31T23:59")) == utc("2027-01-01T00:00")
    assert Cron.parse("0 12 29 2 *").next_after(utc("2026-03-01T00:00")) == utc("2028-02-29T12:00")


def test_both_day_fields_restricted_match_either():
    cron = Cron.parse("0 9 13 * fri")  # the 13th, or any Friday
    assert cron.next_after(utc("2026-12-07T00:00")) == utc("2026-12-11T09:00")  # a Friday
    assert cron.next_after(utc("2026-12-11T10:00")) == utc("2026-12-13T09:00")  # the 13th


def test_times_stay_on_the_wall_clock_across_daylight_saving():
    daily = at("07:00", "Europe/Madrid")
    assert local(daily.next_after(utc("2026-03-28T07:00"))) == "2026-03-29 07:00"
    assert daily.next_after(utc("2026-03-28T07:00")) == utc("2026-03-29T05:00")  # summer: UTC+2
    assert daily.next_after(utc("2026-10-24T07:00")) == utc("2026-10-25T06:00")  # winter: UTC+1


def test_a_time_that_does_not_exist_runs_when_the_gap_ends():
    # 29 March 2026: Madrid's clocks go from 02:00 to 03:00
    slot = at("02:30", "Europe/Madrid").next_after(utc("2026-03-28T12:00"))
    assert local(slot) == "2026-03-29 03:00"
    assert slot == utc("2026-03-29T01:00")


def test_a_time_that_happens_twice_runs_once():
    # 25 October 2026: Madrid's clocks go from 03:00 back to 02:00
    cron = at("02:30", "Europe/Madrid")
    first = cron.next_after(utc("2026-10-24T12:00"))
    assert first == utc("2026-10-25T00:30")  # 02:30 summer time
    assert local(cron.next_after(first)) == "2026-10-26 02:30"


EXPRESSIONS = st.sampled_from(
    [
        "*/7 * * * *",
        "0 7 * * mon-fri",
        "30 2 * * *",
        "15 */5 1,15 * *",
        "0 0 29 2 *",
        "0 9 13 * fri",
        "59 23 31 dec *",
    ]
)


@settings(max_examples=150, deadline=None)
@given(
    EXPRESSIONS,
    st.sampled_from(["UTC", "Europe/Madrid", "America/New_York"]),
    st.datetimes(min_value=datetime(2025, 1, 1), max_value=datetime(2030, 1, 1)),
)
def test_next_after_is_the_first_matching_minute(expression, tz_name, naive):
    """Brute force over every minute: the slot is later, it matches, and no
    matching minute in between was skipped."""
    cron = Cron.parse(expression, tz_name)
    tz = ZoneInfo(tz_name)
    moment = naive.replace(tzinfo=UTC)
    slot = cron.next_after(moment)
    assert slot > moment

    def due(instant: datetime) -> bool:
        wall = instant.astimezone(tz)
        return cron.matches_day(wall.date()) and (wall.hour, wall.minute) in cron.times

    # brute force within two days (longer gaps: only check the slot itself)
    probe = moment.replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = min(slot, moment + timedelta(days=2))
    while probe < limit:
        assert not due(probe) or cron.next_after(probe - timedelta(seconds=1)) == probe
        assert not due(probe), f"{probe} matches before {slot}"
        probe += timedelta(minutes=1)
    wall = slot.astimezone(tz)
    gap = cron._instant(wall.replace(tzinfo=None)) == slot and not due(slot)
    assert due(slot) or gap  # a slot moved out of a daylight-saving gap


# ------------------------------------------------------------------ the runner


class Counter:
    def __init__(self) -> None:
        self.runs = 0

    async def run_once(self) -> int:
        self.runs += 1
        return self.runs


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def test_scheduled_jobs_describe_their_next_run():
    clock = Clock(utc("2026-12-07T10:00"))
    runner = JobRunner(locks=InMemoryLocks(), timezone="Europe/Madrid", clock=clock)
    runner.add("closing", Counter(), at="19:00")
    runner.add("outbox", Counter(), every=1)
    closing, outbox = runner.describe()
    assert closing.schedule == "at 19:00 (Europe/Madrid)" and closing.single
    assert closing.next_run == utc("2026-12-07T18:00")
    assert outbox.schedule is None and outbox.next_run is None


async def test_a_slot_runs_once_across_workers():
    locks = InMemoryLocks()
    job = Counter()
    slot = utc("2026-12-07T07:00")
    first, second = JobRunner(locks=locks), JobRunner(locks=locks)
    for runner in (first, second):
        runner.add("opening", job, at="07:00")
    assert (await first.run_slot("opening", slot)).outcome == "ok"
    # the lease stays after the run: a worker whose clock is late doesn't run it again
    assert (await second.run_slot("opening", slot)).outcome == "skipped"
    assert (await second.run_slot("opening", slot + timedelta(days=1))).outcome == "ok"
    assert job.runs == 2


async def _drive(runner: JobRunner, clock: Clock, until: datetime, monkeypatch) -> None:
    """Run the runner with a fake clock: every wait moves the clock on."""
    stop = asyncio.Event()

    async def wait(event: asyncio.Event, seconds: float) -> bool:
        clock.now += timedelta(seconds=seconds)
        if clock.now >= until:
            event.set()
        await asyncio.sleep(0)
        return event.is_set()

    monkeypatch.setattr(jobs_module, "_wait", wait)
    await asyncio.wait_for(runner.run_forever(stop), timeout=5)


async def test_the_runner_runs_each_slot(monkeypatch):
    clock = Clock(utc("2026-12-07T06:00"))
    runner = JobRunner(locks=InMemoryLocks(), clock=clock)
    opening, closing = Counter(), Counter()
    runner.add("opening", opening, at="07:00")
    runner.add("closing", closing, at=["13:30", "19:00"])
    await _drive(runner, clock, utc("2026-12-09T06:00"), monkeypatch)
    assert (opening.runs, closing.runs) == (2, 4)


async def test_a_missed_slot_is_skipped_without_catch_up(monkeypatch):
    clock = Clock(utc("2026-12-07T07:30"))  # started after the 07:00 slot
    runner = JobRunner(locks=InMemoryLocks(), clock=clock)
    job = Counter()
    runner.add("opening", job, at="07:00")
    await _drive(runner, clock, utc("2026-12-07T12:00"), monkeypatch)
    assert job.runs == 0


async def test_catch_up_runs_a_missed_slot_once(monkeypatch):
    locks = InMemoryLocks()
    clock = Clock(utc("2026-12-07T07:30"))
    job = Counter()
    for _ in range(2):  # a second worker starting later doesn't run it again
        runner = JobRunner(locks=locks, clock=clock)
        runner.add("opening", job, at="07:00", catch_up=timedelta(hours=1))
        await _drive(runner, clock, clock.now + timedelta(minutes=10), monkeypatch)
    assert job.runs == 1


async def test_stopping_while_waiting_for_a_slot():
    runner = JobRunner(locks=InMemoryLocks(), clock=Clock(utc("2026-12-07T06:00")))
    job = Counter()
    runner.add("opening", job, at="07:00")
    stop = asyncio.Event()
    task = asyncio.create_task(runner.run_forever(stop))
    await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, timeout=2)
    assert job.runs == 0


async def test_run_once_can_run_only_some_jobs():
    runner = JobRunner(locks=InMemoryLocks())
    a, b = Counter(), Counter()
    runner.add("a", a, every=60)
    runner.add("b", b, at="07:00")
    assert [r.job for r in await runner.run_once(["b"])] == ["b"]
    assert (a.runs, b.runs) == (0, 1)
    with pytest.raises(KeyError, match="nope"):
        await runner.run_once(["nope"])


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({}, "exactly one of every=, at= or cron=, not none"),
        ({"every": 1, "at": "07:00"}, "not every, at"),
        ({"at": "07:00", "run_at_start": False}, "run_at_start applies to every"),
        ({"every": 1, "timezone": "UTC"}, "apply to at= and cron="),
        ({"cron": "0 7 * *"}, "needs 5 fields"),
        ({"at": "07:00", "catch_up": timedelta(minutes=-1)}, "can't be negative"),
    ],
)
def test_schedule_configuration_errors(kwargs, match):
    with pytest.raises(ConfigurationError, match=match):
        JobRunner(locks=InMemoryLocks()).add("x", Counter(), **kwargs)


def test_scheduled_jobs_need_locks():
    with pytest.raises(ConfigurationError, match="no locks"):
        JobRunner().add("x", Counter(), at="07:00")
