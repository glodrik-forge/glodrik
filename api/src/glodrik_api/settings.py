"""Settings from the environment. `deploy/dev/dev.py env` prints them for development."""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from pathlib import Path


class SettingsError(RuntimeError):
    pass


@dataclass(frozen=True)
class OidcSettings:
    """Signing in through an OpenID Connect provider (oidc.py, docs: design/oidc.md); on when
    GLODRIK_OIDC_ISSUER is set."""
    issuer: str  # https://keycloak.example.com/realms/glodrik
    client_id: str
    client_secret: str
    name: str = "Single sign-on"  # the login page's button: "Sign in with …"
    scopes: str = "openid profile email"
    username_claim: str = "preferred_username"
    groups_claim: str = "groups"
    admin_groups: frozenset[str] = frozenset()  # their members are system admins
    link_by_name: bool = False  # a first sign-in may take over a local user of the same name (not an admin)
    ca_file: Path | None = None  # the provider's CA, besides the system's

    @classmethod
    def from_env(cls, public_url: str | None) -> "OidcSettings | None":
        issuer = os.environ.get("GLODRIK_OIDC_ISSUER", "").rstrip("/")
        if not issuer:
            return None
        local = issuer.startswith(("http://127.0.0.1", "http://localhost"))
        if not issuer.startswith("https://") and not local:
            raise SettingsError("GLODRIK_OIDC_ISSUER must be an https:// URL")
        if not public_url:
            raise SettingsError("GLODRIK_OIDC_ISSUER needs GLODRIK_URL, for the address the provider sends users back to")
        client_id, secret = os.environ.get("GLODRIK_OIDC_CLIENT_ID"), os.environ.get("GLODRIK_OIDC_CLIENT_SECRET")
        if not client_id or not secret:
            raise SettingsError("GLODRIK_OIDC_ISSUER needs GLODRIK_OIDC_CLIENT_ID and GLODRIK_OIDC_CLIENT_SECRET")
        ca = os.environ.get("GLODRIK_OIDC_CA_FILE")
        return cls(
            issuer=issuer, client_id=client_id, client_secret=secret,
            name=os.environ.get("GLODRIK_OIDC_NAME") or "Single sign-on",
            scopes=os.environ.get("GLODRIK_OIDC_SCOPES") or "openid profile email",
            username_claim=os.environ.get("GLODRIK_OIDC_USERNAME_CLAIM") or "preferred_username",
            groups_claim=os.environ.get("GLODRIK_OIDC_GROUPS_CLAIM") or "groups",
            admin_groups=frozenset(g.strip() for g in os.environ.get("GLODRIK_OIDC_ADMIN_GROUPS", "").split(",") if g.strip()),
            link_by_name=os.environ.get("GLODRIK_OIDC_LINK_BY_NAME", "").lower() in ("1", "true", "yes"),
            ca_file=Path(ca) if ca else None,
        )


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
    date_format: str = "iso"  # how dates and times read, in the UI and texts (dates.py FORMATS)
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
    oidc: OidcSettings | None = None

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

        date_format = os.environ.get("GLODRIK_DATE_FORMAT") or "iso"
        if date_format not in ("iso", "eu", "uk", "us"):
            raise SettingsError("GLODRIK_DATE_FORMAT must be iso, eu, uk or us")

        key = base64.b64decode(need("GLODRIK_SECRET_KEY"))
        if len(key) != 32:
            raise SettingsError("GLODRIK_SECRET_KEY must be 32 bytes, base64-encoded")

        ca = os.environ.get("GLODRIK_CA_KEY")
        public_url = (os.environ.get("GLODRIK_URL") or "").rstrip("/") or None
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
            date_format=date_format,
            worker_offline_seconds=float(os.environ.get("GLODRIK_WORKER_OFFLINE_SECONDS", "60")),
            no_worker_timeout_seconds=float(os.environ.get("GLODRIK_NO_WORKER_TIMEOUT_SECONDS", "3600")),
            public_url=public_url,
            notification_interval=float(os.environ.get("GLODRIK_NOTIFICATION_INTERVAL", "5")),
            commit_retention_days=int(os.environ.get("GLODRIK_COMMIT_RETENTION_DAYS", "90")),
            oidc=OidcSettings.from_env(public_url),
        )
