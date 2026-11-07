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
    admin_token: str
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

    @classmethod
    def from_env(cls) -> "Settings":
        def need(name: str) -> str:
            value = os.environ.get(name)
            if not value:
                raise SettingsError(f"{name} is not set")
            return value

        admin, worker = need("SINDRI_ADMIN_TOKEN"), need("SINDRI_WORKER_TOKEN")
        for name, token in (("SINDRI_ADMIN_TOKEN", admin), ("SINDRI_WORKER_TOKEN", worker)):
            if len(token) < 32:
                raise SettingsError(f"{name} must be at least 32 characters")
        if admin == worker:
            raise SettingsError("SINDRI_ADMIN_TOKEN and SINDRI_WORKER_TOKEN must differ")

        key = base64.b64decode(need("SINDRI_SECRET_KEY"))
        if len(key) != 32:
            raise SettingsError("SINDRI_SECRET_KEY must be 32 bytes, base64-encoded")

        ca = os.environ.get("SINDRI_CA_KEY")
        return cls(
            database_url=need("SINDRI_DATABASE_URL"),
            valkey_url=need("SINDRI_VALKEY_URL"),
            admin_token=admin,
            worker_token=worker,
            secret_key=key,
            ca_key=Path(ca) if ca else None,
            valkey_prefix=os.environ.get("SINDRI_VALKEY_PREFIX", "sindri"),
            cert_validity_hours=float(os.environ.get("SINDRI_CERT_VALIDITY_HOURS", "8")),
            event_retention_days=int(os.environ.get("SINDRI_EVENT_RETENTION_DAYS", "90")),
            maintenance_interval=float(os.environ.get("SINDRI_MAINTENANCE_INTERVAL", "5")),
        )
