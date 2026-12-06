"""When scheduled jobs run: clock times (``at``) and cron expressions.

```python
runner.add("opening", OpenDay(...), at="07:00", timezone="Europe/Madrid")
runner.add("hourly", Sync(...), cron="5 * * * *")
```

A ``Cron`` gives the next slot after a moment: ``next_after(moment)``. Times
are wall-clock times in the schedule's time zone, so a daily job stays at
07:00 across daylight-saving changes:

- a time that doesn't exist (clocks go forward) runs at the first minute that
  exists after it;
- a time that happens twice (clocks go back) runs once, the first time.

Cron expressions have the five standard fields: minute, hour, day of month,
month and day of week, with ``*``, lists (``1,15``), ranges (``9-17``), steps
(``*/15``, ``9-17/2``) and names (``jan``-``dec``, ``sun``-``sat``; 0 and 7
are Sunday). When both day fields are restricted, a day matches either one,
as in classic cron. See docs/jobs.md#clock-times-and-cron.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from resource_engine.errors import ConfigurationError

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
# (name, low, high, names: the first name's number)
_FIELDS = (
    ("minute", 0, 59, None),
    ("hour", 0, 23, None),
    ("day of month", 1, 31, None),
    ("month", 1, 12, (_MONTHS, 1)),
    ("day of week", 0, 7, (_DAYS, 0)),
)
#: How far ahead ``next_after`` looks: ``0 0 29 2 mon`` (a Monday 29 February)
#: can be 28 years away.
_HORIZON_DAYS = 366 * 40


def zone(name: str | tzinfo | None) -> tzinfo:
    """The time zone ``name`` (an IANA name such as ``Europe/Madrid``); UTC for ``None``.
    Raises ``ConfigurationError`` for unknown names."""
    if name is None:
        return UTC
    if isinstance(name, tzinfo):
        return name
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigurationError(
            f"Unknown time zone {name!r}",
            hint="Use an IANA name such as 'Europe/Madrid' or 'UTC'.",
            doc="docs/jobs.md#clock-times-and-cron",
        ) from exc


@dataclass(frozen=True)
class Cron:
    """A wall-clock schedule: the minutes of the day it runs at, and its days.

    Build one with ``Cron.parse("0 7 * * mon-fri")`` or ``at("07:00", "19:00")``.
    """

    times: tuple[tuple[int, int], ...]  # (hour, minute), sorted
    days_of_month: frozenset[int]
    months: frozenset[int]
    days_of_week: frozenset[int]  # 0 Sunday ... 6 Saturday
    any_day_of_month: bool
    any_day_of_week: bool
    timezone: tzinfo
    text: str

    @classmethod
    def parse(cls, expression: str, timezone: str | tzinfo | None = None) -> Cron:
        """The schedule of a five-field cron expression. Raises
        ``ConfigurationError`` naming the field that is wrong."""
        parts = expression.split()
        if len(parts) != 5:
            raise _invalid(
                expression, f"needs 5 fields (minute hour day month weekday), not {len(parts)}"
            )
        values = [
            _field(expression, part, *spec) for part, spec in zip(parts, _FIELDS, strict=True)
        ]
        minutes, hours, days, months, weekdays = values
        return cls(
            times=tuple((h, m) for h in sorted(hours) for m in sorted(minutes)),
            days_of_month=frozenset(days),
            months=frozenset(months),
            days_of_week=frozenset(d % 7 for d in weekdays),
            any_day_of_month=parts[2] == "*",
            any_day_of_week=parts[4] == "*",
            timezone=zone(timezone),
            text=f"cron {' '.join(parts)}",
        )

    # ------------------------------------------------------------- the slots

    def matches_day(self, day: date) -> bool:
        """Whether the schedule runs on ``day``."""
        if day.month not in self.months:
            return False
        in_month = day.day in self.days_of_month
        in_week = (day.weekday() + 1) % 7 in self.days_of_week
        if self.any_day_of_month and self.any_day_of_week:
            return True
        if self.any_day_of_month:
            return in_week
        if self.any_day_of_week:
            return in_month
        return in_month or in_week  # both restricted: either one, as in cron

    def next_after(self, moment: datetime) -> datetime:
        """The first slot strictly after ``moment`` (an aware datetime), in UTC."""
        if moment.tzinfo is None:
            raise ValueError("next_after needs an aware datetime")
        local = moment.astimezone(self.timezone)
        day = local.date()
        for _ in range(_HORIZON_DAYS):
            if self.matches_day(day):
                for hour, minute in self.times:
                    slot = self._instant(datetime.combine(day, time(hour, minute)))
                    if slot > moment:
                        return slot
            day += timedelta(days=1)
        raise ConfigurationError(f"{self.text} never runs", doc="docs/jobs.md#clock-times-and-cron")

    def _instant(self, wall: datetime) -> datetime:
        """The UTC instant of a wall-clock time: the first one when it happens
        twice, the end of the gap when it doesn't happen."""
        first = wall.replace(tzinfo=self.timezone, fold=0).astimezone(UTC)
        if first.astimezone(self.timezone).replace(tzinfo=None) == wall:
            return first
        # in a gap: the instants either side read as other wall times; the gap
        # ends at the first minute whose wall time is at or after this one
        other = wall.replace(tzinfo=self.timezone, fold=1).astimezone(UTC)
        candidate = min(first, other)
        while candidate.astimezone(self.timezone).replace(tzinfo=None) < wall:
            candidate += timedelta(minutes=1)
        return candidate

    def describe(self) -> str:
        """``cron 5 * * * * (UTC)`` or ``at 07:00, 19:00 (Europe/Madrid)``."""
        return f"{self.text} ({_zone_name(self.timezone)})"


def at(times: str | Iterable[str], timezone: str | tzinfo | None = None) -> Cron:
    """A daily schedule at ``"HH:MM"`` (one or several)."""
    listed = [times] if isinstance(times, str) else list(times)
    if not listed:
        raise ConfigurationError("at= needs at least one time", doc="docs/jobs.md")
    pairs = sorted({_clock_time(t) for t in listed})
    return Cron(
        times=tuple(pairs),
        days_of_month=frozenset(range(1, 32)),
        months=frozenset(range(1, 13)),
        days_of_week=frozenset(range(7)),
        any_day_of_month=True,
        any_day_of_week=True,
        timezone=zone(timezone),
        text="at " + ", ".join(f"{h:02d}:{m:02d}" for h, m in pairs),
    )


def _clock_time(text: str) -> tuple[int, int]:
    hour, sep, minute = str(text).partition(":")
    if sep and hour.isdigit() and minute.isdigit() and len(minute) == 2:
        h, m = int(hour), int(minute)
        if h <= 23 and m <= 59:
            return h, m
    raise ConfigurationError(
        f"at={text!r} is not a time of day",
        hint="Use 'HH:MM', such as '07:00' or '19:30'.",
        doc="docs/jobs.md#clock-times-and-cron",
    )


def _zone_name(tz: tzinfo) -> str:
    return getattr(tz, "key", None) or str(tz)


def _invalid(expression: str, reason: str) -> ConfigurationError:
    return ConfigurationError(
        f"Cron {expression!r}: {reason}",
        hint="Five fields: minute hour day-of-month month day-of-week, e.g. '0 7 * * mon-fri'.",
        doc="docs/jobs.md#clock-times-and-cron",
    )


def _field(
    expression: str,
    text: str,
    name: str,
    low: int,
    high: int,
    names: tuple[Sequence[str], int] | None,
) -> set[int]:
    def number(token: str) -> int:
        token = token.lower()
        if names is not None and token in names[0]:
            return names[0].index(token) + names[1]
        if not token.isdigit():
            raise _invalid(expression, f"{name} field: {token!r} is not a number")
        value = int(token)
        if not low <= value <= high:
            raise _invalid(expression, f"{name} field: {value} is outside {low}-{high}")
        return value

    out: set[int] = set()
    for item in text.split(","):
        if not item:
            raise _invalid(expression, f"{name} field: empty item in {text!r}")
        span, slash, step_text = item.partition("/")
        step = 1
        if slash:
            if not step_text.isdigit() or int(step_text) == 0:
                raise _invalid(expression, f"{name} field: step {step_text!r} must be positive")
            step = int(step_text)
        if span == "*":
            start, end = low, high
        elif "-" in span:
            first, _, last = span.partition("-")
            start, end = number(first), number(last)
            if start > end:
                raise _invalid(expression, f"{name} field: range {span!r} goes backwards")
        else:
            start = number(span)
            end = high if slash else start
        out.update(range(start, end + 1, step))
    return out


__all__ = ["Cron", "at", "zone"]
