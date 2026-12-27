# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik on two versions at once, during a rolling update (internal/glodrik/high-availability.md).

- COMPATIBLE_FROM: the oldest release this one works with. API instances and workers of it or newer share the
  database, the queues, the job spec and the internal API; older workers get no jobs. The release workflow's
  checklist moves it to the previous release once that release's code meets the rules in AGENTS.md.
- The level: the oldest release among the API hosts and workers seen in the last LEVEL_DAYS (removing a host from
  the topology forgets it at once). A feature that the previous release can't read waits for it: require() refuses
  it with 409 until every host runs its release.

Versions count by their release: 0.2.4rc1 and 0.2.4.dev3+g1234 are 0.2.4. "unknown" (a checkout without an
installed package) counts as this release.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select

from . import models as m
from . import topology

COMPATIBLE_FROM = "0.3.0"
LEVEL_DAYS = 7

Release = tuple[int, int, int]


def release(version: str | None) -> Release | None:
    """The release of a version, None for one that names none."""
    found = re.match(r"(\d+)\.(\d+)\.(\d+)", version or "")
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def text(r: Release) -> str:
    return ".".join(map(str, r))


def own() -> Release:
    return release(topology.version()) or release(COMPATIBLE_FROM) or (0, 0, 0)


def compatible(version: str | None) -> bool:
    """A worker of this version may get jobs: it's at least COMPATIBLE_FROM, or this API's own (between releases,
    the code still names the last release). An unknown one may not."""
    r = release(version)
    floor = release(COMPATIBLE_FROM)
    return r is not None and (r == own() or (floor is not None and r >= floor))


@dataclass
class Host:
    """An API host or a worker that counts for the level."""

    kind: str  # "api" or "worker"
    name: str
    version: str
    release: Release
    seen_at: datetime


def hosts(session, now: datetime | None = None) -> list[Host]:
    """The API hosts and workers seen in the last LEVEL_DAYS, this API's own host first. Reads only the columns it
    needs: check-update runs it before the migration, on a database without this release's new columns."""
    now = now or datetime.now(UTC)
    since = now - timedelta(days=LEVEL_DAYS)
    out = [Host("api", topology.HOST, topology.version(), own(), now)]
    apis = select(m.ApiHost.name, m.ApiHost.version, m.ApiHost.seen_at).where(
        m.ApiHost.seen_at >= since, m.ApiHost.name != topology.HOST
    )
    workers = select(m.Worker.name, m.Worker.version, m.Worker.last_seen_at).where(m.Worker.last_seen_at >= since)
    for kind, query in (("api", apis.order_by(m.ApiHost.name)), ("worker", workers.order_by(m.Worker.name))):
        for name, version, seen_at in session.execute(query):
            if (r := release(version)) is not None:
                out.append(Host(kind, name, version, r, seen_at))
    return out


def level(session, now: datetime | None = None) -> Release:
    """The oldest release among the hosts: what every one of them understands."""
    return min(h.release for h in hosts(session, now))


def incompatible(session, replaced: set[str]) -> list[Host]:
    """The other hosts this release can't run beside: the installer refuses an update while there are any
    (check-update). replaced: the names of the host being updated, which go away with it."""
    return [h for h in hosts(session)[1:] if h.name not in replaced and not compatible(h.version)]


def require(session, since: str, feature: str) -> None:
    """Refuses the feature (409) while a host runs a release older than since."""
    needed = release(since)
    if needed is None or level(session) >= needed:
        return
    behind = sorted({h.name for h in hosts(session) if h.release < needed})
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        f"{feature}: available once all hosts run Glodrik {text(needed)} ({', '.join(behind)} not yet)",
    )
