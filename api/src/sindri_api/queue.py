"""Job queue and event stream in Valkey.

- <prefix>:jobs: one entry per launched playbook job ({"job_id": ...}).
  Workers read it as the consumer group "workers" and acknowledge an entry
  when the job is done, so a job of a crashed worker stays pending in the group.
- <prefix>:syncs: the same for project syncs, read by workers that take syncs.
- <prefix>:synced: successful syncs ({"project_id", "revision", "source"}).
  Every worker that doesn't take syncs reads all of it (no group) and copies
  the project's clone from the source.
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
    def syncs(self) -> str:
        return f"{self.prefix}:syncs"

    @property
    def synced(self) -> str:
        return f"{self.prefix}:synced"

    @property
    def events(self) -> str:
        return f"{self.prefix}:events"

    def login_failures(self, username: str) -> str:
        return f"{self.prefix}:login-failures:{username}"


def ensure_groups(v: valkey.Valkey, keys: Keys) -> None:
    for stream, group in ((keys.jobs, JOB_GROUP), (keys.syncs, JOB_GROUP), (keys.events, EVENT_GROUP)):
        try:
            v.xgroup_create(stream, group, id="0", mkstream=True)
        except valkey.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise


def enqueue(v: valkey.Valkey, keys: Keys, job_id: str, kind: str = "playbook") -> None:
    v.xadd(keys.syncs if kind == "project_sync" else keys.jobs, {"job_id": job_id})


SYNCED_MAXLEN = 10_000  # workers only need the recent ones; a missing commit is copied at job start


def announce_sync(v: valkey.Valkey, keys: Keys, synced: dict) -> None:
    v.xadd(keys.synced, synced, maxlen=SYNCED_MAXLEN, approximate=True)
