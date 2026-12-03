# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When schedules run (recurrence.py), in time zones and across daylight saving."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from glodrik_api.recurrence import RuleError, check, describe, next_after, upcoming

VIE = "Europe/Vienna"


def local(rule: dict, tz: str, after: str, count: int = 5) -> list[str]:
    from zoneinfo import ZoneInfo

    start = datetime.fromisoformat(after).replace(tzinfo=ZoneInfo(tz))
    return [d.astimezone(ZoneInfo(tz)).strftime("%a %Y-%m-%d %H:%M") for d in upcoming(check(rule), tz, start, count)]


def test_once():
    r = check({"frequency": "once", "start": "2026-12-01T22:00"})
    assert local(r, VIE, "2026-11-30T00:00") == ["Tue 2026-12-01 22:00"]
    assert next_after(r, VIE, datetime(2026, 12, 2, tzinfo=UTC)) is None


def test_every_two_weeks_on_two_days_at_two_times():
    r = {
        "frequency": "weeks",
        "interval": 2,
        "start": "2026-11-30T03:00",
        "weekdays": ["thu", "mon"],
        "times": ["15:30", "03:00"],
    }
    assert local(r, VIE, "2026-11-29T00:00", 6) == [
        "Mon 2026-11-30 03:00",
        "Mon 2026-11-30 15:30",
        "Thu 2026-12-03 03:00",
        "Thu 2026-12-03 15:30",
        "Mon 2026-12-14 03:00",
        "Mon 2026-12-14 15:30",
    ]
    assert check(r)["weekdays"] == ["mon", "thu"] and check(r)["times"] == ["03:00", "15:30"]


def test_months_last_day_first_monday_and_day_31():
    r = {
        "frequency": "months",
        "start": "2027-01-01T06:00",
        "monthdays": [-1],
        "weekdays_of_month": [{"nth": 1, "weekday": "mon"}],
    }
    assert local(r, VIE, "2027-01-01T00:00", 5) == [
        "Mon 2027-01-04 06:00",
        "Sun 2027-01-31 06:00",
        "Mon 2027-02-01 06:00",
        "Sun 2027-02-28 06:00",
        "Mon 2027-03-01 06:00",
    ]
    # Day 31 is skipped in shorter months.
    r31 = {"frequency": "months", "start": "2027-01-31T06:00"}
    assert local(r31, VIE, "2027-01-01T00:00", 3) == [
        "Sun 2027-01-31 06:00",
        "Wed 2027-03-31 06:00",
        "Mon 2027-05-31 06:00",
    ]
    last_fri = {
        "frequency": "months",
        "interval": 3,
        "start": "2027-01-01T06:00",
        "weekdays_of_month": [{"nth": -1, "weekday": "fri"}],
    }
    assert local(last_fri, VIE, "2027-01-01T00:00", 2) == ["Fri 2027-01-29 06:00", "Fri 2027-04-30 06:00"]


def test_daylight_saving():
    # Clocks go forward at 02:00 on 2027-03-28 in Vienna: 02:30 doesn't exist and runs at 03:30.
    daily = {"frequency": "days", "start": "2027-03-26T02:30"}
    assert local(daily, VIE, "2027-03-26T00:00", 4) == [
        "Fri 2027-03-26 02:30",
        "Sat 2027-03-27 02:30",
        "Sun 2027-03-28 03:30",
        "Mon 2027-03-29 02:30",
    ]
    # Clocks go back at 03:00 on 2027-10-31: 02:30 exists twice and runs once.
    assert local({"frequency": "days", "start": "2027-10-30T02:30"}, VIE, "2027-10-30T00:00", 3) == [
        "Sat 2027-10-30 02:30",
        "Sun 2027-10-31 02:30",
        "Mon 2027-11-01 02:30",
    ]
    # Hours are real hours: across the change the wall clock jumps.
    hourly = {"frequency": "hours", "interval": 1, "start": "2027-03-28T00:30"}
    assert local(hourly, VIE, "2027-03-28T00:00", 3) == [
        "Sun 2027-03-28 00:30",
        "Sun 2027-03-28 01:30",
        "Sun 2027-03-28 03:30",
    ]


def test_minutes_and_end():
    r = {"frequency": "minutes", "interval": 15, "start": "2026-12-01T00:05", "end": "2026-12-01"}
    assert local(r, "UTC", "2026-12-01T23:40", 3) == ["Tue 2026-12-01 23:50"]
    minutely = {"frequency": "minutes", "interval": 1, "start": "2026-12-01T08:00"}
    assert local(minutely, "UTC", "2026-12-01T08:00", 3) == [
        "Tue 2026-12-01 08:01",
        "Tue 2026-12-01 08:02",
        "Tue 2026-12-01 08:03",
    ]
    days = {"frequency": "days", "interval": 3, "start": "2026-12-01T08:00", "end": "2026-12-07"}
    assert local(days, "UTC", "2026-11-01T00:00", 5) == [
        "Tue 2026-12-01 08:00",
        "Fri 2026-12-04 08:00",
        "Mon 2026-12-07 08:00",
    ]


@pytest.mark.parametrize(
    "rule,error",
    [
        ({"frequency": "yearly", "start": "2026-12-01T00:00"}, "frequency"),
        ({"frequency": "minutes", "interval": 0, "start": "2026-12-01T00:00"}, "interval"),
        ({"frequency": "days", "start": "tomorrow"}, "start"),
        ({"frequency": "days", "start": "2026-12-01T00:00", "times": ["25:00"]}, "times"),
        ({"frequency": "days", "start": "2026-12-01T00:00", "weekdays": ["mon"]}, "weekdays"),
        ({"frequency": "weeks", "start": "2026-12-01T00:00", "weekdays": ["monday"]}, "weekdays"),
        ({"frequency": "months", "start": "2026-12-01T00:00", "monthdays": [0]}, "monthdays"),
        (
            {"frequency": "months", "start": "2026-12-01T00:00", "weekdays_of_month": [{"nth": 6, "weekday": "mon"}]},
            "weekdays_of_month",
        ),
        ({"frequency": "days", "start": "2026-12-01T00:00", "end": "2026-11-01"}, "before the start"),
        ({"frequency": "once", "start": "2026-12-01T00:00", "end": "2026-12-02"}, "single run"),
        ({"frequency": "days", "start": "2026-12-01T00:00", "colour": "teal"}, "unknown key"),
    ],
)
def test_invalid_rules(rule, error):
    with pytest.raises(RuleError, match=error):
        check(rule)


def test_unknown_time_zone():
    with pytest.raises(RuleError, match="time zone"):
        next_after(check({"frequency": "once", "start": "2026-12-01T00:00"}), "Mars/Olympus", datetime.now(UTC))


def test_describe():
    assert (
        describe(check({"frequency": "weeks", "interval": 2, "start": "2026-11-30T03:00", "weekdays": ["mon", "thu"]}))
        == "every 2 weeks on Monday and Thursday at 03:00"
    )
    assert (
        describe(
            check(
                {
                    "frequency": "months",
                    "start": "2027-01-01T06:00",
                    "monthdays": [-1, 15],
                    "weekdays_of_month": [{"nth": 1, "weekday": "mon"}],
                    "end": "2027-12-31",
                }
            )
        )
        == "every month on day 15, the last day and the first Monday at 06:00 until 2027-12-31"
    )
    assert describe(check({"frequency": "once", "start": "2026-12-01T22:00"})) == "once at 2026-12-01 22:00"
    assert (
        describe(check({"frequency": "minutes", "interval": 30, "start": "2026-12-01T00:00"}))
        == "every 30 minutes from 2026-12-01 00:00"
    )
