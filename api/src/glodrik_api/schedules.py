# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The scheduler (docs: design/schedules.md): a thread in every API process that starts the due schedules'
jobs. Each due schedule is locked (FOR UPDATE SKIP LOCKED), so with several API processes each run starts
once; routes.run_schedule starts the job or records why not, and sets the next run first."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime

from sqlalchemy import select

from . import models as m

log = logging.getLogger(__name__)
BATCH = 100


def run_due(state, now: datetime | None = None) -> int:
    """Runs the schedules due at now; returns how many."""
    from .routes import run_schedule  # routes imports half the API; not at module load

    now = now or datetime.now(UTC)
    with state.sessions() as session:
        due = session.scalars(
            select(m.Schedule.id)
            .where(m.Schedule.enabled, m.Schedule.next_run_at <= now)
            .order_by(m.Schedule.next_run_at)
            .limit(BATCH)
        ).all()
    count = 0
    for id in due:
        with state.sessions() as session:
            sch = session.scalars(
                select(m.Schedule)
                .where(m.Schedule.id == id, m.Schedule.enabled, m.Schedule.next_run_at <= now)
                .with_for_update(skip_locked=True)
            ).first()
            if sch is None:
                continue  # another API process has it, or it changed meanwhile
            try:
                run_schedule(session, state, sch, now)
                count += 1
            except Exception:  # noqa: BLE001 - one broken schedule mustn't stop the others
                log.exception("schedule %s failed", id)
    return count


class Scheduler(threading.Thread):
    """run_due() every interval seconds, and at once after wake() (a schedule was saved)."""

    def __init__(self, state, interval: float = 15.0) -> None:
        super().__init__(name="glodrik-scheduler", daemon=True)
        self.state, self.interval = state, interval
        self.stopping, self.woken = threading.Event(), threading.Event()

    def run(self) -> None:
        while not self.stopping.is_set():
            self.woken.clear()
            try:
                run_due(self.state)
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("scheduler failed, retrying")
            self.woken.wait(self.interval)

    def wake(self) -> None:
        self.woken.set()

    def stop(self) -> None:
        self.stopping.set()
        self.woken.set()
