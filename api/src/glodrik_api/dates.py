# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How dates and times read in texts (GLODRIK_DATE_FORMAT; docs: api/README.md): one format for the whole
installation, the UI's too (it gets it with /me). Set once at start (app.create_app)."""

from __future__ import annotations

from datetime import date, datetime, time

# name: (a date's pattern, a clock's pattern)
FORMATS = {
    "iso": ("%Y-%m-%d", "%H:%M"),  # 2026-11-28 15:00
    "eu": ("%d.%m.%Y", "%H:%M"),  # 28.11.2026 15:00
    "uk": ("%d/%m/%Y", "%H:%M"),  # 28/11/2026 15:00
    "us": ("%m/%d/%Y", "%I:%M %p"),  # 11/28/2026 03:00 PM
}
DEFAULT = "iso"
FORMAT = DEFAULT


def configure(name: str) -> None:
    global FORMAT
    if name not in FORMATS:
        raise ValueError(f"date format: one of {', '.join(FORMATS)}")
    FORMAT = name


def day(d: date) -> str:
    return d.strftime(FORMATS[FORMAT][0])


def clock(t: time | datetime) -> str:
    out = t.strftime(FORMATS[FORMAT][1])
    return out[1:] if FORMAT == "us" and out.startswith("0") else out  # 3:00 PM


def stamp(dt: datetime, seconds: bool = False) -> str:
    """A date and time: 2026-11-28 15:00 (with seconds: 15:00:07)."""
    text = clock(dt)
    if seconds:
        text = text.replace(dt.strftime(":%M"), dt.strftime(":%M:%S"), 1)
    return f"{day(dt)} {text}"
