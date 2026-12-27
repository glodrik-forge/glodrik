# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Settings: bootstrap from the environment, installation-wide ones from the environment or the settings page
(FIELDS). `dev/dev.py env` prints the environment for development."""

from __future__ import annotations

import base64
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any


class SettingsError(RuntimeError):
    pass


def secret_env(name: str) -> str | None:
    """A secret from the variable or from the file that <name>_FILE names (a container platform's mounted secret),
    without the line break at its end; None without either."""
    value, path = os.environ.get(name), os.environ.get(f"{name}_FILE")
    if not path:
        return value or None
    if value:
        raise SettingsError(f"{name} and {name}_FILE are both set")
    try:
        value = Path(path).read_text().rstrip("\r\n")
    except (OSError, UnicodeDecodeError) as e:
        raise SettingsError(f"{name}_FILE: {e}") from None
    if not value:
        raise SettingsError(f"{name}_FILE: {path} is empty")
    return value


def need_secret(name: str) -> str:
    """secret_env, for one that must be set."""
    value = secret_env(name)
    if value is None:
        raise SettingsError(f"{name} is not set")
    return value


@dataclass(frozen=True)
class OidcSettings:
    """Signing in through an OpenID Connect provider (oidc.py); on when an issuer is set."""

    issuer: str  # https://keycloak.example.com/realms/glodrik
    client_id: str
    client_secret: str
    name: str = "Single sign-on"  # the login page's button: "Sign in with …"
    scopes: str = "openid profile email"
    username_claim: str = "preferred_username"
    groups_claim: str = "groups"
    admin_groups: frozenset[str] = frozenset()  # their members are system admins
    link_by_name: bool = False  # a first sign-in may take over a local user of the same name (not an admin)
    ca: str | None = None  # the provider's CA certificates (PEM), besides the system's


# --- installation-wide settings ----------------------------------------------------------------------------
# Each can be set in the environment (GLODRIK_…, which wins and locks it on the settings
# page) or on the settings page (stored in the database, settings_store.py); otherwise its default applies.
# Bootstrap values (database, Valkey, keys, tokens) and internal intervals are environment only.


@dataclass(frozen=True)
class Field:
    key: str  # a Settings attribute, or oidc_<OidcSettings attribute>
    env: str
    kind: str  # url, choice, number, integer, text, secret, list, bool, pem, patterns
    default: Any = None
    low: float | None = None
    high: float | None = None
    choices: tuple[str, ...] = ()

    def parse_env(self, raw: str) -> Any:
        """The environment's text as a value; a file's content for pem (the variable names the file)."""
        try:
            if self.kind == "pem":
                return self.check(Path(raw).read_text())
            if self.kind in ("number", "integer"):
                return self.check(float(raw))
            if self.kind == "bool":
                return raw.strip().lower() in ("1", "true", "yes")
            if self.kind == "list":
                return self.check([x.strip() for x in raw.split(",") if x.strip()])
            if self.kind == "patterns":  # a pattern may hold commas: one per line
                return self.check([x for x in raw.splitlines() if x.strip()])
            return self.check(raw)
        except (ValueError, OSError) as e:
            raise SettingsError(f"{self.env}: {e}") from None

    def check(self, value: Any) -> Any:
        """The value checked and normalized (ValueError says why); None or "" is the default (or none)."""
        if value is None or value == "" or value == []:
            return None
        k = self.kind
        if k in ("number", "integer"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("must be a number")
            if k == "integer" and value != int(value):
                raise ValueError("must be a whole number")
            if (self.low is not None and value < self.low) or (self.high is not None and value > self.high):
                raise ValueError(f"must be between {self.low:g} and {self.high:g}")
            return int(value) if k == "integer" else float(value)
        if k == "bool":
            if not isinstance(value, bool):
                raise ValueError("must be true or false")
            return value
        if k == "list":
            if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
                raise ValueError("must be a list of names")
            if len(value) > 100 or any(len(x) > 255 for x in value):
                raise ValueError("at most 100 names of 255 characters")
            return sorted({x.strip() for x in value})
        if k == "patterns":
            return _patterns(value)
        if not isinstance(value, str):
            raise ValueError("must be text")
        value = value.strip()
        if k == "choice" and value not in self.choices:
            raise ValueError(f"must be one of {', '.join(self.choices)}")
        if k == "url":
            value = value.rstrip("/")
            local = value.startswith(("http://127.0.0.1", "http://localhost"))
            https_only = self.key == "oidc_issuer"
            if not (value.startswith("https://") or (value.startswith("http://") and (local or not https_only))):
                raise ValueError(
                    "must be an https:// address" if https_only else "must be an http:// or https:// address"
                )
            if len(value) > 1024 or any(c.isspace() for c in value):
                raise ValueError("isn't an address")
        if k == "pem" and "-----BEGIN CERTIFICATE-----" not in value:
            raise ValueError("must hold PEM certificates")
        if k in ("text", "secret", "choice") and len(value) > 1024:
            raise ValueError("is too long")
        if self.key == "otlp_headers" and not all(
            "=" in part and part.split("=", 1)[0].strip() for part in value.split(",") if part.strip()
        ):
            raise ValueError("must be key=value pairs, comma-separated (Authorization=Bearer%20…)")
        if k == "pem" and len(value) > 200_000:
            raise ValueError("is too long")
        return value


def _patterns(value: Any) -> list[str]:
    """Regular expressions, as the worker's masker compiles them (Python's re): each must compile and must not
    match empty text, which would mask everywhere."""
    if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
        raise ValueError("must be a list of patterns")
    if len(value) > 50 or any(len(x) > 500 for x in value):
        raise ValueError("at most 50 patterns of 500 characters")
    for pattern in value:
        try:
            compiled = re.compile(pattern)
        except re.error as e:
            raise ValueError(f"{pattern}: {e}") from None
        if compiled.search(""):
            raise ValueError(f"{pattern}: matches empty text")
    return list(dict.fromkeys(value))


FIELDS: tuple[Field, ...] = (
    Field("public_url", "GLODRIK_URL", "url"),
    Field("host_request_url", "GLODRIK_HOST_REQUEST_URL", "url"),
    Field("date_format", "GLODRIK_DATE_FORMAT", "choice", "iso", choices=("iso", "eu", "uk", "us")),
    Field("oidc_issuer", "GLODRIK_OIDC_ISSUER", "url"),
    Field("oidc_client_id", "GLODRIK_OIDC_CLIENT_ID", "text"),
    Field("oidc_client_secret", "GLODRIK_OIDC_CLIENT_SECRET", "secret"),
    Field("oidc_name", "GLODRIK_OIDC_NAME", "text", "Single sign-on"),
    Field("oidc_scopes", "GLODRIK_OIDC_SCOPES", "text", "openid profile email"),
    Field("oidc_username_claim", "GLODRIK_OIDC_USERNAME_CLAIM", "text", "preferred_username"),
    Field("oidc_groups_claim", "GLODRIK_OIDC_GROUPS_CLAIM", "text", "groups"),
    Field("oidc_admin_groups", "GLODRIK_OIDC_ADMIN_GROUPS", "list", []),
    Field("oidc_link_by_name", "GLODRIK_OIDC_LINK_BY_NAME", "bool", False),
    Field("oidc_ca", "GLODRIK_OIDC_CA_FILE", "pem"),
    Field("cert_validity_hours", "GLODRIK_CERT_VALIDITY_HOURS", "number", 8.0, 0.25, 168),
    Field("worker_offline_seconds", "GLODRIK_WORKER_OFFLINE_SECONDS", "number", 60.0, 30, 86400),
    Field("no_worker_timeout_seconds", "GLODRIK_NO_WORKER_TIMEOUT_SECONDS", "number", 3600.0, 0, 30 * 86400),
    Field("fact_cache_hours", "GLODRIK_FACT_CACHE_HOURS", "number", 4.0, 0, 8760),
    Field("test_run_max_mb", "GLODRIK_TEST_RUN_MAX_MB", "number", 50.0, 1, 1024),
    Field("library_max_mb", "GLODRIK_LIBRARY_MAX_MB", "number", 100.0, 1, 10240),
    Field("event_retention_days", "GLODRIK_EVENT_RETENTION_DAYS", "integer", 90, 0, 3650),
    Field("commit_retention_days", "GLODRIK_COMMIT_RETENTION_DAYS", "integer", 90, 0, 3650),
    Field("mask_patterns", "GLODRIK_MASK_PATTERNS", "patterns", []),
    # OpenTelemetry's own variables: the environment's win, as for every setting (telemetry.py).
    Field("otlp_endpoint", "OTEL_EXPORTER_OTLP_ENDPOINT", "url"),
    Field("otlp_headers", "OTEL_EXPORTER_OTLP_HEADERS", "secret"),
    # Glodrik's metrics store, by resolution (metrics_store.py).
    Field("metrics_retention_15s_days", "GLODRIK_METRICS_RETENTION_15S_DAYS", "integer", 3, 1, 30),
    Field("metrics_retention_1m_days", "GLODRIK_METRICS_RETENTION_1M_DAYS", "integer", 7, 1, 90),
    Field("metrics_retention_1h_days", "GLODRIK_METRICS_RETENTION_1H_DAYS", "integer", 90, 1, 3650),
)
BY_KEY = {f.key: f for f in FIELDS}


def env_values() -> dict[str, Any]:
    """The settings the environment sets (and so locks), checked."""
    values = {}
    for f in FIELDS:
        # Not OpenTelemetry's own variables: its SDK reads them itself.
        own_secret = f.kind == "secret" and f.env.startswith("GLODRIK_")
        raw = secret_env(f.env) if own_secret else os.environ.get(f.env)
        if raw and raw.strip():
            values[f.key] = f.parse_env(raw)
    return values


def oidc_settings(values: dict[str, Any], public_url: str | None) -> OidcSettings | None:
    """Single sign-on from the settings' values; None without an issuer. Refuses an incomplete configuration."""

    def get(key: str) -> Any:
        return values[key] if values.get(key) is not None else BY_KEY[key].default

    issuer = get("oidc_issuer")
    if not issuer:
        return None
    if not public_url:
        raise SettingsError("single sign-on needs Glodrik's public address, where the provider sends users back to")
    if not get("oidc_client_id") or not get("oidc_client_secret"):
        raise SettingsError("single sign-on needs the client ID and the client secret")
    return OidcSettings(
        issuer=issuer,
        client_id=get("oidc_client_id"),
        client_secret=get("oidc_client_secret"),
        name=get("oidc_name"),
        scopes=get("oidc_scopes"),
        username_claim=get("oidc_username_claim"),
        groups_claim=get("oidc_groups_claim"),
        admin_groups=frozenset(get("oidc_admin_groups")),
        link_by_name=bool(get("oidc_link_by_name")),
        ca=get("oidc_ca"),
    )


def apply(base: "Settings", values: dict[str, Any]) -> "Settings":
    """base with every installation-wide setting from values, or its default (raises SettingsError)."""
    simple = {
        f.key: values[f.key] if values.get(f.key) is not None else f.default
        for f in FIELDS
        if not f.key.startswith("oidc_")
    }
    return replace(base, **simple, oidc=oidc_settings(values, simple["public_url"]))


@dataclass(frozen=True)
class LibraryS3:
    """The Library's tarballs in an S3-compatible bucket (library_store.S3Store) instead of GLODRIK_LIBRARY_DIR."""

    bucket: str
    endpoint: str | None = None  # none: AWS S3
    region: str | None = None
    access_key: str | None = None  # none: boto3's own chain (AWS_* variables, an instance or pod role)
    secret_key: str | None = field(default=None, repr=False)
    prefix: str = ""
    ca: str | None = None  # a CA bundle file for the endpoint


def library_s3_from_env() -> LibraryS3 | None:
    bucket = os.environ.get("GLODRIK_LIBRARY_S3_BUCKET")
    if not bucket:
        return None
    access, secret = secret_env("GLODRIK_LIBRARY_S3_ACCESS_KEY"), secret_env("GLODRIK_LIBRARY_S3_SECRET_KEY")
    if (access is None) != (secret is None):
        raise SettingsError("GLODRIK_LIBRARY_S3_ACCESS_KEY and GLODRIK_LIBRARY_S3_SECRET_KEY go together")
    return LibraryS3(
        bucket=bucket,
        endpoint=os.environ.get("GLODRIK_LIBRARY_S3_ENDPOINT") or None,
        region=os.environ.get("GLODRIK_LIBRARY_S3_REGION") or None,
        access_key=access,
        secret_key=secret,
        prefix=os.environ.get("GLODRIK_LIBRARY_S3_PREFIX", ""),
        ca=os.environ.get("GLODRIK_LIBRARY_S3_CA_FILE") or None,
    )


@dataclass(frozen=True)
class Settings:
    database_url: str
    valkey_url: str
    worker_token: str
    secret_key: bytes  # 32 bytes, AES-256-GCM for stored credentials
    ca_key: Path | None  # SSH user CA that signs gateway certificates
    management_ee: str | None = None  # Glodrik's management EE, as the workers' setting; none: not offered for jobs
    valkey_prefix: str = "glodrik"
    cert_validity_hours: float = 8.0
    # Raw job events are deleted this many days after a job finished; their
    # summaries stay. 0 keeps them forever.
    event_retention_days: int = 90
    # Seconds between summarizing finished jobs (summaries.Maintenance); 0 turns
    # the background work off, for tests that run it themselves.
    maintenance_interval: float = 5.0
    update_interval: float = 5.0  # seconds between looks at the running update (updates.py); 0: none here
    scheduler_interval: float = 15.0  # seconds between looks for due schedules; 0: no scheduler here
    date_format: str = "iso"  # how dates and times read, in the UI and texts (dates.py FORMATS)
    # A worker without a heartbeat for this long is offline: it gets no jobs, and its pending jobs
    # are assigned again (dispatch.py).
    worker_offline_seconds: float = 60.0
    # A pending job no worker could take for this long ends with an error saying why (dispatch.py). 0: it waits.
    no_worker_timeout_seconds: float = 3600.0
    # Glodrik's address as users open it, for links in notifications (https://glodrik.example.com); none: no links.
    public_url: str | None = None
    # Host requests (host_requests.py): the address hosts call, on the host request port
    # (https://glodrik.example.com:8444), for the template page and the jobs that set hosts up; and the secret that
    # the proxy in front of that port adds to each request, which is how the API knows a request came that way, with
    # the proxy's word for the client's certificate and address. Without the secret, host requests are refused.
    host_request_url: str | None = None
    host_request_secret: str | None = field(default=None, repr=False)
    notification_interval: float = 5.0  # seconds between looks for notifications to send; 0: none sent here
    # Workers keep the commits of jobs that finished within this many days (and always each branch's latest
    # sync, the project's commit and those of unfinished jobs); older ones may go (retention.py). 0 keeps all.
    commit_retention_days: int = 90
    # Jobs get a host's stored facts while they're no older than this (facts.py); 0: always.
    fact_cache_hours: float = 4.0
    test_run_max_mb: float = 50.0  # the largest working copy a test run may upload (compressed)
    # The Library: the largest collection tarball, and where its tarballs are stored, by
    # SHA-256, shared by every API instance: an S3-compatible bucket, else a directory (with a bucket, the directory
    # only takes uploads while they are checked); neither: nothing can be published.
    library_max_mb: float = 100.0
    library_dir: Path | None = None
    library_s3: LibraryS3 | None = None
    # The admins' own masking patterns, besides the worker's built-in detectors (worker: mask.py); in every job spec.
    mask_patterns: tuple[str, ...] = ()
    # Where the API and the workers send OpenTelemetry's signals (telemetry.py): an OTLP/HTTP base address and its
    # headers (key=value, comma-separated); none: nothing is sent.
    otlp_endpoint: str | None = None
    otlp_headers: str | None = None
    # Days the metrics store keeps its 15 s values, its minutes and its hours (metrics_store.py).
    metrics_retention_15s_days: int = 3
    metrics_retention_1m_days: int = 7
    metrics_retention_1h_days: int = 90
    oidc: OidcSettings | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        worker = need_secret("GLODRIK_WORKER_TOKEN")
        if len(worker) < 32:
            raise SettingsError("GLODRIK_WORKER_TOKEN must be at least 32 characters")

        key = base64.b64decode(need_secret("GLODRIK_SECRET_KEY"))
        if len(key) != 32:
            raise SettingsError("GLODRIK_SECRET_KEY must be 32 bytes, base64-encoded")

        ca = os.environ.get("GLODRIK_CA_KEY")
        host_request_secret = secret_env("GLODRIK_HOST_REQUEST_SECRET")
        if host_request_secret is not None and len(host_request_secret) < 32:
            raise SettingsError("GLODRIK_HOST_REQUEST_SECRET must be at least 32 characters")
        library = os.environ.get("GLODRIK_LIBRARY_DIR")
        base = cls(
            database_url=need_secret("GLODRIK_DATABASE_URL"),
            valkey_url=need_secret("GLODRIK_VALKEY_URL"),
            worker_token=worker,
            secret_key=key,
            ca_key=Path(ca) if ca else None,
            library_dir=Path(library) if library else None,
            library_s3=library_s3_from_env(),
            management_ee=os.environ.get("GLODRIK_MANAGEMENT_EE") or None,
            host_request_secret=host_request_secret,
            valkey_prefix=os.environ.get("GLODRIK_VALKEY_PREFIX", "glodrik"),
            maintenance_interval=float(os.environ.get("GLODRIK_MAINTENANCE_INTERVAL", "5")),
            update_interval=float(os.environ.get("GLODRIK_UPDATE_INTERVAL", "5")),
            scheduler_interval=float(os.environ.get("GLODRIK_SCHEDULER_INTERVAL", "15")),
            notification_interval=float(os.environ.get("GLODRIK_NOTIFICATION_INTERVAL", "5")),
        )
        # The environment's own; the settings page's are added once the database is reachable (settings_store.py).
        return apply(base, env_values())
