# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Job queues and event stream in Valkey.

- <prefix>:worker:<name>: the jobs the API assigned to that worker ({"job_id": ..., "kind": ...},
  see dispatch.py). The worker reads it as the consumer group "workers" and
  acknowledges an entry when the job is done, so a job of a crashed worker
  stays pending in the group.
- <prefix>:synced: successful syncs ({"project_id", "revision", "source"}).
  Every worker that copies reads all of it (no group) and copies the
  project's clone from the source.
- <prefix>:events: job events from workers ({"job_id", "event"}). The API
  reads it as the consumer group "store" and writes the events to
  PostgreSQL. With several API instances, each event is stored once.
- <prefix>:cancel:<job id>: set when a running job is to be canceled; its
  worker checks for it every second and stops the job.
- <prefix>:api:<instance>: each API instance's heartbeat (a hash that
  expires), for the topology view.
- <prefix>:frontend:<host>: each frontend's heartbeat with its latest figures
  (a hash that expires; frontends.py), for the topology view.

The prefix (GLODRIK_VALKEY_PREFIX, default "glodrik") keeps test runs apart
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
    prefix: str = "glodrik"

    def worker(self, name: str) -> str:
        return f"{self.prefix}:worker:{name}"

    def previews(self, name: str) -> str:
        """A worker's variable previews (dispatch.assign_preview)."""
        return f"{self.prefix}:previews:{name}"

    @property
    def synced(self) -> str:
        return f"{self.prefix}:synced"

    @property
    def events(self) -> str:
        return f"{self.prefix}:events"

    def cancel(self, job_id: str) -> str:
        return f"{self.prefix}:cancel:{job_id}"

    def api(self, instance: str) -> str:
        return f"{self.prefix}:api:{instance}"

    def frontend(self, instance: str) -> str:
        return f"{self.prefix}:frontend:{instance}"

    def login_failures(self, username: str) -> str:
        return f"{self.prefix}:login-failures:{username}"

    def oidc_state(self, state: str) -> str:
        """A started OIDC sign-in (oidc.py): its nonce, PKCE verifier and browser binding."""
        return f"{self.prefix}:oidc-state:{state}"

    def oidc_code(self, code_hash: str) -> str:
        """A finished OIDC sign-in's one-time code (its hash), for the session's token."""
        return f"{self.prefix}:oidc-code:{code_hash}"


def ensure_groups(v: valkey.Valkey, keys: Keys) -> None:
    try:
        v.xgroup_create(keys.events, EVENT_GROUP, id="0", mkstream=True)
    except valkey.ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise


def assign(v: valkey.Valkey, keys: Keys, worker: str, job_id: str, kind: str) -> None:
    """The job on the worker's queue; with its kind, so the worker runs Library jobs and
    updates of Glodrik ("update") beside the others."""
    v.xadd(keys.worker(worker), {"job_id": job_id, "kind": kind})


def queued(v: valkey.Valkey, keys: Keys, worker: str) -> set[str]:
    """The jobs on the worker's queue that it hasn't read yet, or read and not acknowledged (waiting for a slot or
    running): those it has. A Valkey failover may lose an entry, and with it a job (dispatch.resend)."""
    key = keys.worker(worker)
    try:
        groups = v.xinfo_groups(key)
    except valkey.ResponseError:  # no queue yet
        return set()
    group = next((g for g in groups if _text(g["name"]) == JOB_GROUP), None)
    last = _text(group["last-delivered-id"]) if group else "0-0"
    pending = {_text(p["message_id"]) for p in v.xpending_range(key, JOB_GROUP, "-", "+", 10_000)} if group else set()
    start = min(pending, key=_entry_order) if pending else f"({last}"
    return {
        _text(fields[b"job_id"])
        for entry_id, fields in v.xrange(key, start, "+")
        if _text(entry_id) in pending or _entry_order(_text(entry_id)) > _entry_order(last)
    }


def _text(value) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


def _entry_order(entry_id: str) -> tuple[int, int]:
    ms, _, seq = entry_id.partition("-")
    return int(ms), int(seq or 0)


SYNCED_MAXLEN = 10_000  # workers only need the recent ones; a missing commit is copied at job start


def announce_sync(v: valkey.Valkey, keys: Keys, synced: dict) -> None:
    v.xadd(keys.synced, synced, maxlen=SYNCED_MAXLEN, approximate=True)


CANCEL_TTL = 86400  # longer than a worker needs to notice; the key is only a signal


def request_cancel(v: valkey.Valkey, keys: Keys, job_id: str) -> None:
    """Tells the job's worker to stop it: it checks <prefix>:cancel:<job id> while the job runs."""
    v.set(keys.cancel(job_id), "1", ex=CANCEL_TTL)
