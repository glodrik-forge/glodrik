"""Settings from the environment. `sindri-deploy/dev/dev.py env` prints them for development."""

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
    valkey_prefix: str = "sindri"
    cert_validity_hours: float = 8.0
    # Raw job events are deleted this many days after a job finished; their
    # summaries stay. 0 keeps them forever.
    event_retention_days: int = 90
    # Seconds between summarizing finished jobs (summaries.Maintenance); 0 turns
    # the background work off, for tests that run it themselves.
    maintenance_interval: float = 5.0
    # Grafana per organization (grafana.py); off without grafana_url.
    grafana_url: str | None = None  # Grafana's own address, e.g. http://sindri-grafana:3000/grafana
    grafana_admin_user: str = "grafana@admin"
    grafana_admin_password: str | None = None
    grafana_db_host: str | None = None  # PostgreSQL as Grafana reaches it, host:port
    grafana_db_name: str | None = None  # default: the API's database
    grafana_db_sslmode: str = "disable"
    grafana_sync_interval: float = 60.0  # also right after changes that matter
    # A worker without a heartbeat for this long is offline: it gets no jobs, and its pending jobs
    # are assigned again (dispatch.py).
    worker_offline_seconds: float = 60.0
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

        worker = need("SINDRI_WORKER_TOKEN")
        if len(worker) < 32:
            raise SettingsError("SINDRI_WORKER_TOKEN must be at least 32 characters")

        key = base64.b64decode(need("SINDRI_SECRET_KEY"))
        if len(key) != 32:
            raise SettingsError("SINDRI_SECRET_KEY must be 32 bytes, base64-encoded")

        ca = os.environ.get("SINDRI_CA_KEY")
        return cls(
            database_url=need("SINDRI_DATABASE_URL"),
            valkey_url=need("SINDRI_VALKEY_URL"),
            worker_token=worker,
            secret_key=key,
            ca_key=Path(ca) if ca else None,
            valkey_prefix=os.environ.get("SINDRI_VALKEY_PREFIX", "sindri"),
            cert_validity_hours=float(os.environ.get("SINDRI_CERT_VALIDITY_HOURS", "8")),
            event_retention_days=int(os.environ.get("SINDRI_EVENT_RETENTION_DAYS", "90")),
            maintenance_interval=float(os.environ.get("SINDRI_MAINTENANCE_INTERVAL", "5")),
            worker_offline_seconds=float(os.environ.get("SINDRI_WORKER_OFFLINE_SECONDS", "60")),
            commit_retention_days=int(os.environ.get("SINDRI_COMMIT_RETENTION_DAYS", "90")),
            **cls._grafana(),
        )

    @staticmethod
    def _grafana() -> dict:
        url = os.environ.get("SINDRI_GRAFANA_URL")
        if not url:
            return {}
        out = {"grafana_url": url.rstrip("/"),
               "grafana_admin_user": os.environ.get("SINDRI_GRAFANA_ADMIN_USER", "grafana@admin"),
               "grafana_admin_password": os.environ.get("SINDRI_GRAFANA_ADMIN_PASSWORD"),
               "grafana_db_host": os.environ.get("SINDRI_GRAFANA_DB_HOST"),
               "grafana_db_name": os.environ.get("SINDRI_GRAFANA_DB_NAME"),
               "grafana_db_sslmode": os.environ.get("SINDRI_GRAFANA_DB_SSLMODE", "disable"),
               "grafana_sync_interval": float(os.environ.get("SINDRI_GRAFANA_SYNC_INTERVAL", "60"))}
        for key, name in (("grafana_admin_password", "SINDRI_GRAFANA_ADMIN_PASSWORD"),
                          ("grafana_db_host", "SINDRI_GRAFANA_DB_HOST")):
            if not out[key]:
                raise SettingsError(f"{name} is needed with SINDRI_GRAFANA_URL")
        return out
