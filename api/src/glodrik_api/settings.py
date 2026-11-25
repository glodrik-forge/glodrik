"""Settings from the environment. `deploy/dev/dev.py env` prints them for development."""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from pathlib import Path


class SettingsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    database_url: str
    valkey_url: str
    worker_token: str
    secret_key: bytes  # 32 bytes, AES-256-GCM for stored credentials
    ca_key: Path | None  # SSH user CA that signs gateway certificates
    valkey_prefix: str = "glodrik"
    cert_validity_hours: float = 8.0
    # Raw job events are deleted this many days after a job finished; their
    # summaries stay. 0 keeps them forever.
    event_retention_days: int = 90
    # Seconds between summarizing finished jobs (summaries.Maintenance); 0 turns
    # the background work off, for tests that run it themselves.
    maintenance_interval: float = 5.0
    scheduler_interval: float = 15.0  # seconds between looks for due schedules; 0: no scheduler here
    # A worker without a heartbeat for this long is offline: it gets no jobs, and its pending jobs
    # are assigned again (dispatch.py).
    worker_offline_seconds: float = 60.0
    # A pending job no worker could take for this long ends with an error saying why (dispatch.py). 0: it waits.
    no_worker_timeout_seconds: float = 3600.0
    # Glodrik's address as users open it, for links in notifications (https://glodrik.example.com); none: no links.
    public_url: str | None = None
    notification_interval: float = 5.0  # seconds between looks for notifications to send; 0: none sent here
    # Workers keep the commits of jobs that finished within this many days (and always each branch's latest
    # sync, the project's commit and those of unfinished jobs); older ones may go (retention.py). 0 keeps all.
    commit_retention_days: int = 90

    @classmethod
    def from_env(cls) -> "Settings":
        def need(name: str) -> str:
            value = os.environ.get(name)
            if not value:
                raise SettingsError(f"{name} is not set")
            return value

        worker = need("GLODRIK_WORKER_TOKEN")
        if len(worker) < 32:
            raise SettingsError("GLODRIK_WORKER_TOKEN must be at least 32 characters")

        key = base64.b64decode(need("GLODRIK_SECRET_KEY"))
        if len(key) != 32:
            raise SettingsError("GLODRIK_SECRET_KEY must be 32 bytes, base64-encoded")

        ca = os.environ.get("GLODRIK_CA_KEY")
        return cls(
            database_url=need("GLODRIK_DATABASE_URL"),
            valkey_url=need("GLODRIK_VALKEY_URL"),
            worker_token=worker,
            secret_key=key,
            ca_key=Path(ca) if ca else None,
            valkey_prefix=os.environ.get("GLODRIK_VALKEY_PREFIX", "glodrik"),
            cert_validity_hours=float(os.environ.get("GLODRIK_CERT_VALIDITY_HOURS", "8")),
            event_retention_days=int(os.environ.get("GLODRIK_EVENT_RETENTION_DAYS", "90")),
            maintenance_interval=float(os.environ.get("GLODRIK_MAINTENANCE_INTERVAL", "5")),
            scheduler_interval=float(os.environ.get("GLODRIK_SCHEDULER_INTERVAL", "15")),
            worker_offline_seconds=float(os.environ.get("GLODRIK_WORKER_OFFLINE_SECONDS", "60")),
            no_worker_timeout_seconds=float(os.environ.get("GLODRIK_NO_WORKER_TIMEOUT_SECONDS", "3600")),
            public_url=os.environ.get("GLODRIK_URL") or None,
            notification_interval=float(os.environ.get("GLODRIK_NOTIFICATION_INTERVAL", "5")),
            commit_retention_days=int(os.environ.get("GLODRIK_COMMIT_RETENTION_DAYS", "90")),
        )
