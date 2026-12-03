# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stores job events from Valkey in PostgreSQL.

A background thread per API instance reads the event stream as consumer
group "store". Events are inserted idempotently (unique job_id + counter),
then acknowledged, so a crash between the two only causes a harmless retry.
Events for jobs that don't exist are acknowledged and dropped.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import uuid

import valkey
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import models as m
from . import telemetry
from .queue import EVENT_GROUP, Keys, ensure_groups
from .summaries import derive

log = logging.getLogger("glodrik.events")


def _no_nul(value):
    """value with NUL characters and lone surrogates (binary output Python decoded) replaced: PostgreSQL
    stores them neither in text nor in JSON, and one in an event (a playbook printing a binary file) would
    fail the whole batch."""
    if isinstance(value, str):
        if "\x00" in value:
            value = value.replace("\x00", "\ufffd")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            value = value.encode("utf-8", "replace").decode("utf-8")
        return value
    if isinstance(value, dict):
        return {_no_nul(k): _no_nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_no_nul(v) for v in value]
    return value


def rows_from_entries(entries) -> list[dict]:
    rows = []
    for _id, fields in entries:
        try:
            job_id = uuid.UUID(fields[b"job_id"].decode())
            ev = _no_nul(json.loads(fields[b"event"]))
            data = ev.get("event_data") or {}
            rows.append(
                {
                    "job_id": job_id,
                    "counter": int(ev["counter"]),
                    "event": str(ev.get("event", ""))[:63],
                    "host": data.get("host"),
                    "task": data.get("task"),
                    "stdout": ev.get("stdout") or "",
                    "data": ev,
                    **derive(ev),
                }
            )
        except (KeyError, ValueError, TypeError) as e:
            log.warning("dropping malformed event entry: %s", e)
    return rows


def store(sessions, entries) -> int:
    rows = rows_from_entries(entries)
    if not rows:
        return 0
    with sessions() as session:
        existing = set(session.scalars(select(m.Job.id).where(m.Job.id.in_({r["job_id"] for r in rows}))))
        rows = [r for r in rows if r["job_id"] in existing]
        if rows:
            session.execute(
                insert(m.JobEvent).values(rows).on_conflict_do_nothing(index_elements=["job_id", "counter"])
            )
            session.commit()
            telemetry.EVENTS_STORED.add(len(rows))
    return len(rows)


class EventStore(threading.Thread):
    def __init__(self, v: valkey.Valkey, keys: Keys, sessions) -> None:
        super().__init__(name="glodrik-event-store", daemon=True)
        self.v, self.keys, self.sessions = v, keys, sessions
        self.consumer = f"{socket.gethostname()}-{os.getpid()}"
        self.stopping = threading.Event()

    def run(self) -> None:
        ensure_groups(self.v, self.keys)
        while not self.stopping.is_set():
            try:
                # Take over entries another instance read but never acknowledged.
                _, claimed, _ = self.v.xautoclaim(
                    self.keys.events, EVENT_GROUP, self.consumer, min_idle_time=60_000, count=500
                )
                batches = [claimed] if claimed else []
                resp = self.v.xreadgroup(EVENT_GROUP, self.consumer, {self.keys.events: ">"}, count=500, block=500)
                batches += [entries for _stream, entries in resp or []]
                for entries in batches:
                    store(self.sessions, entries)
                    self.v.xack(self.keys.events, EVENT_GROUP, *[eid for eid, _ in entries])
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("event store failed, retrying")
                self.stopping.wait(2)

    def stop(self) -> None:
        self.stopping.set()
