# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""GLODRIK_DATE_FORMAT: texts (schedule descriptions, notifications) read dates as the UI does."""

from datetime import datetime

import pytest

from glodrik_api import dates, recurrence


@pytest.fixture(autouse=True)
def _reset():
    yield
    dates.configure(dates.DEFAULT)


RULE = {
    "frequency": "weeks",
    "interval": 1,
    "start": "2026-11-28T15:00",
    "weekdays": ["mon"],
    "times": ["03:00", "15:30"],
    "end": "2026-12-31",
}


@pytest.mark.parametrize(
    "name,stamp,text",
    [
        ("iso", "2026-11-28 15:04", "every week on Monday at 03:00 and 15:30 until 2026-12-31"),
        ("eu", "28.11.2026 15:04", "every week on Monday at 03:00 and 15:30 until 31.12.2026"),
        ("uk", "28/11/2026 15:04", "every week on Monday at 03:00 and 15:30 until 31/12/2026"),
        ("us", "11/28/2026 3:04 PM", "every week on Monday at 3:00 AM and 3:30 PM until 12/31/2026"),
    ],
)
def test_formats(name, stamp, text):
    dates.configure(name)
    assert dates.stamp(datetime(2026, 11, 28, 15, 4, 7)) == stamp
    assert recurrence.describe(recurrence.check(RULE)) == text


def test_seconds_and_unknown():
    assert dates.stamp(datetime(2026, 11, 28, 15, 4, 7), seconds=True) == "2026-11-28 15:04:07"
    dates.configure("us")
    assert dates.stamp(datetime(2026, 11, 28, 0, 4, 7), seconds=True) == "11/28/2026 12:04:07 AM"
    with pytest.raises(ValueError):
        dates.configure("nonsense")
