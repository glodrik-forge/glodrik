# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When a schedule runs (docs: design/schedules.md): a rule the form can build, in a time zone.

    {"frequency": "weeks", "interval": 2, "start": "2026-12-01T03:00", "weekdays": ["mon", "thu"],
     "times": ["03:00", "15:30"], "end": "2027-06-30"}

frequency: once (at start), minutes or hours (every interval from start, in real time, so daylight saving
doesn't stretch or shrink them), days, weeks (on weekdays) or months (on monthdays, -1 the last day, or on
weekdays_of_month such as {"nth": 1, "weekday": "mon"}, nth -1 the last), at times of the day (default: the
start's). interval counts days, weeks (from the start's week) or months (from the start's month). Times are
wall-clock times in the schedule's time zone: one that doesn't exist (the hour skipped when clocks go forward)
runs when the clock has passed it, one that exists twice (when clocks go back) runs the first time. Day 31 is
skipped in shorter months, as in iCalendar; -1 is the last day of every month. end is the last local date
(inclusive).
"""

from __future__ import annotations

import calendar
import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import dates

FREQUENCIES = ("once", "minutes", "hours", "days", "weeks", "months")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MAX_TIMES = 24
HORIZON_DAYS = 366 * 10  # rules that match nothing within ten years have no next run
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
KEYS = {"frequency", "interval", "start", "times", "weekdays", "monthdays", "weekdays_of_month", "end"}


class RuleError(ValueError):
    pass


def zone(name: str) -> ZoneInfo:
    try:
        if not name or "/" not in name and name != "UTC":
            raise ZoneInfoNotFoundError(name)
        return ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError:
        raise RuleError(f"unknown time zone {name!r}: an IANA name such as Europe/Vienna or UTC") from None


def _time(v: object, what: str) -> time:
    if not isinstance(v, str) or not (m := TIME_RE.match(v)):
        raise RuleError(f"{what}: a time such as 03:00, not {v!r}")
    return time(int(m[1]), int(m[2]))


def check(rule: object) -> dict:
    """The rule in its normal form, or RuleError."""
    if not isinstance(rule, dict):
        raise RuleError("a rule with frequency and start")
    unknown = sorted(set(rule) - KEYS)
    if unknown:
        raise RuleError(f"unknown key{'s' if len(unknown) > 1 else ''}: {', '.join(unknown)}")
    freq = rule.get("frequency")
    if freq not in FREQUENCIES:
        raise RuleError(f"frequency: one of {', '.join(FREQUENCIES)}")
    interval = rule.get("interval", 1)
    if isinstance(interval, bool) or not isinstance(interval, int) or not 1 <= interval <= 1000:
        raise RuleError("interval: a whole number from 1 to 1000")
    try:
        start = datetime.strptime(rule.get("start") or "", "%Y-%m-%dT%H:%M")
    except TypeError, ValueError:
        raise RuleError("start: a local date and time such as 2026-12-01T03:00") from None
    out: dict = {
        "frequency": freq,
        "interval": 1 if freq == "once" else interval,
        "start": start.strftime("%Y-%m-%dT%H:%M"),
        "times": [],
        "weekdays": [],
        "monthdays": [],
        "weekdays_of_month": [],
        "end": None,
    }
    if rule.get("end") is not None:
        if freq == "once":
            raise RuleError("end: not for a single run")
        try:
            end = date.fromisoformat(rule["end"]) if isinstance(rule["end"], str) else None
        except ValueError:
            end = None
        if end is None:
            raise RuleError("end: a date such as 2027-06-30")
        if end < start.date():
            raise RuleError("end: before the start")
        out["end"] = end.isoformat()
    daily = freq in ("days", "weeks", "months")
    for key in ("times", "weekdays", "monthdays", "weekdays_of_month"):
        if (
            rule.get(key)
            and not daily
            or (key == "weekdays" and rule.get(key) and freq != "weeks")
            or (key in ("monthdays", "weekdays_of_month") and rule.get(key) and freq != "months")
        ):
            raise RuleError(f"{key}: not for frequency {freq}")
    if daily:
        times = rule.get("times") or [start.strftime("%H:%M")]
        if not isinstance(times, list) or len(times) > MAX_TIMES:
            raise RuleError(f"times: a list of at most {MAX_TIMES} times")
        out["times"] = sorted({_time(t, "times").strftime("%H:%M") for t in times})
    if freq == "weeks":
        days = rule.get("weekdays") or [WEEKDAYS[start.weekday()]]
        if not isinstance(days, list) or any(d not in WEEKDAYS for d in days):
            raise RuleError(f"weekdays: some of {', '.join(WEEKDAYS)}")
        out["weekdays"] = sorted(set(days), key=WEEKDAYS.index)
    if freq == "months":
        mdays, nths = rule.get("monthdays") or [], rule.get("weekdays_of_month") or []
        if not isinstance(mdays, list) or any(
            isinstance(d, bool) or not isinstance(d, int) or not (1 <= d <= 31 or d == -1) for d in mdays
        ):
            raise RuleError("monthdays: days 1 to 31, or -1 for the last day")
        if not isinstance(nths, list):
            raise RuleError("weekdays_of_month: a list such as [{nth: 1, weekday: mon}]")
        clean = []
        for n in nths:
            if (
                not isinstance(n, dict)
                or set(n) != {"nth", "weekday"}
                or n["weekday"] not in WEEKDAYS
                or isinstance(n["nth"], bool)
                or n["nth"] not in (1, 2, 3, 4, 5, -1)
            ):
                raise RuleError("weekdays_of_month: {nth: 1 to 5 or -1 (the last), weekday: mon to sun}")
            clean.append({"nth": n["nth"], "weekday": n["weekday"]})
        if not mdays and not clean:
            mdays = [start.day]
        out["monthdays"] = sorted(set(mdays), key=lambda d: d if d > 0 else 99)
        out["weekdays_of_month"] = sorted(
            {(c["nth"], c["weekday"]) for c in clean}, key=lambda c: (c[0] % 99, WEEKDAYS.index(c[1]))
        )
        out["weekdays_of_month"] = [{"nth": a, "weekday": b} for a, b in out["weekdays_of_month"]]
    return out


def _utc(day: date, t: time, tz: ZoneInfo) -> datetime:
    """A wall-clock time as UTC: fold=0 puts a skipped time after the gap and a doubled one first."""
    local = datetime.combine(day, t, tzinfo=tz)
    return local.astimezone(UTC)


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def _matches(rule: dict, start: date, d: date) -> bool:
    freq, interval = rule["frequency"], rule["interval"]
    if freq == "days":
        return (d - start).days % interval == 0
    if freq == "weeks":
        weeks = ((d - timedelta(days=d.weekday())) - (start - timedelta(days=start.weekday()))).days // 7
        return weeks % interval == 0 and WEEKDAYS[d.weekday()] in rule["weekdays"]
    if _months_between(start, d) % interval:
        return False
    last = calendar.monthrange(d.year, d.month)[1]
    if d.day in rule["monthdays"] or (-1 in rule["monthdays"] and d.day == last):
        return True
    for n in rule["weekdays_of_month"]:
        if WEEKDAYS[d.weekday()] != n["weekday"]:
            continue
        if n["nth"] == -1 and d.day + 7 > last:
            return True
        if n["nth"] > 0 and (d.day - 1) // 7 + 1 == n["nth"]:
            return True
    return False


def next_after(rule: dict, tz_name: str, after: datetime) -> datetime | None:
    """The first run strictly after `after` (aware), in UTC, or None if there's none (a single run that's
    past, the end reached, or nothing within ten years)."""
    tz = zone(tz_name)
    start_local = datetime.strptime(rule["start"], "%Y-%m-%dT%H:%M")
    start = _utc(start_local.date(), start_local.time(), tz)
    end = date.fromisoformat(rule["end"]) if rule["end"] else None
    freq = rule["frequency"]
    if freq == "once":
        return start if start > after else None
    if freq in ("minutes", "hours"):
        step = timedelta(minutes=rule["interval"]) if freq == "minutes" else timedelta(hours=rule["interval"])
        if after < start:
            nxt = start
        else:
            nxt = start + step * ((after - start) // step + 1)
        if end is not None and nxt.astimezone(tz).date() > end:
            return None
        return nxt
    times = [_time(t, "times") for t in rule["times"]]
    first = max(start_local.date(), after.astimezone(tz).date() - timedelta(days=1))
    for offset in range(HORIZON_DAYS):
        d = first + timedelta(days=offset)
        if end is not None and d > end:
            return None
        if not _matches(rule, start_local.date(), d):
            continue
        for t in times:
            at = _utc(d, t, tz)
            if at > after and at >= start:
                return at
    return None


def upcoming(rule: dict, tz_name: str, after: datetime, count: int) -> list[datetime]:
    out: list[datetime] = []
    while len(out) < count and (nxt := next_after(rule, tz_name, out[-1] if out else after)) is not None:
        out.append(nxt)
    return out


WEEKDAY_NAMES = dict(
    zip(WEEKDAYS, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"), strict=True)
)
NTH = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", -1: "last"}


def describe(rule: dict) -> str:
    """In plain words, for lists and the audit log: "every 2 weeks on Monday and Thursday at 03:00"."""
    f, n = rule["frequency"], rule["interval"]
    start = dates.stamp(datetime.strptime(rule["start"], "%Y-%m-%dT%H:%M"))
    if f == "once":
        return f"once at {start}"
    unit = {"minutes": "minute", "hours": "hour", "days": "day", "weeks": "week", "months": "month"}[f]
    every = f"every {unit}" if n == 1 else f"every {n} {unit}s"
    if f in ("minutes", "hours"):
        text = f"{every} from {start}"
    else:
        parts = [every]
        if f == "weeks":
            parts.append("on " + _and([WEEKDAY_NAMES[d] for d in rule["weekdays"]]))
        if f == "months":
            days = [("the last day" if d == -1 else f"day {d}") for d in rule["monthdays"]]
            days += [f"the {NTH[w['nth']]} {WEEKDAY_NAMES[w['weekday']]}" for w in rule["weekdays_of_month"]]
            parts.append("on " + _and(days))
        parts.append("at " + _and([dates.clock(datetime.strptime(t, "%H:%M")) for t in rule["times"]]))
        text = " ".join(parts)
    return text + (f" until {dates.day(date.fromisoformat(rule['end']))}" if rule["end"] else "")


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
