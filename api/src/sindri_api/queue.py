"""Job queue and event stream in Valkey.

- <prefix>:jobs: one entry per launched job ({"job_id": ...}). Workers read
  it as the consumer group "workers" and acknowledge an entry when the job is
  done, so a job of a crashed worker stays pending in the group.
- <prefix>:events: job events from workers ({"job_id", "event"}). The API
  reads it as the consumer group "store" and writes the events to
  PostgreSQL. With several API instances, each event is stored once.

The prefix (SINDRI_VALKEY_PREFIX, default "sindri") keeps test runs apart
from a development instance on the same Valkey.
"""

from __future__ import annotations

from dataclasses import dataclass

import valkey

JOB_GROUP = "workers"
EVENT_GROUP = "store"
EVENTS_MAXLEN = 1_000_000  # approximate trim; events are in PostgreSQL by then


@dataclass(frozen=True)
class Keys:
    prefix: str = "sindri"

    @property
    def jobs(self) -> str:
        return f"{self.prefix}:jobs"

    @property
    def events(self) -> str:
        return f"{self.prefix}:events"

    def login_failures(self, username: str) -> str:
        return f"{self.prefix}:login-failures:{username}"


def ensure_groups(v: valkey.Valkey, keys: Keys) -> None:
    for stream, group in ((keys.jobs, JOB_GROUP), (keys.events, EVENT_GROUP)):
        try:
            v.xgroup_create(stream, group, id="0", mkstream=True)
        except valkey.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise


def enqueue(v: valkey.Valkey, keys: Keys, job_id: str) -> None:
    v.xadd(keys.jobs, {"job_id": job_id})
