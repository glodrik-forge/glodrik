# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The settings page's values (docs: design/settings.md): installation-wide settings (settings.FIELDS) stored in the
database, a secret one encrypted, applied on top of the environment, which wins and locks what it sets.

Every API instance holds the effective settings in app.state.settings. Saving applies them at once and counts up a
version in Valkey; the other instances look at it every few seconds (Watcher) and load them again. What a setting
drives follows: dates, single sign-on, the dispatcher's and the maintenance's values.
"""

from __future__ import annotations

import logging
import threading
import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import audit, crypto, dates, oidc, telemetry
from . import models as m
from .settings import BY_KEY, FIELDS, Settings, SettingsError, apply, env_values

log = logging.getLogger("glodrik.settings")
NAMESPACE = uuid.UUID("6c1f8a52-3b0e-4d97-9a51-0f2e7c4b8d13")  # a secret setting's id, for its encryption


def _id(key: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, key)


def stored(session: Session, secret_key: bytes) -> dict[str, Any]:
    """The values set on the settings page (secrets decrypted); unknown keys ignored."""
    out: dict[str, Any] = {}
    for row in session.scalars(select(m.SettingValue)):
        f = BY_KEY.get(row.key)
        if f is None:
            continue
        if f.kind == "secret":
            if row.secret:
                out[row.key] = crypto.decrypt_value(secret_key, "setting", _id(row.key), row.secret)
        elif row.value is not None:
            out[row.key] = row.value
    return out


def install(state, new: Settings) -> None:
    """Makes new the effective settings of this API instance, and what they drive follow."""
    old = state.settings
    state.settings = new
    dates.configure(new.date_format)
    if new.oidc != old.oidc or new.public_url != old.public_url or getattr(state, "oidc", None) is None and new.oidc:
        state.oidc = oidc.Provider(new.oidc, f"{new.public_url}/api/oidc/callback") if new.oidc else None
    if (d := getattr(state, "dispatcher", None)) is not None:
        d.offline_seconds, d.no_worker_seconds = new.worker_offline_seconds, new.no_worker_timeout_seconds
    if (mt := getattr(state, "maintenance", None)) is not None:
        mt.retention_days = new.event_retention_days
    telemetry.configure(new.otlp_endpoint, new.otlp_headers)


def reload(state) -> None:
    """Loads the settings page's values again and applies them under the environment's; keeps the current
    settings if they don't make a working configuration (logged)."""
    try:
        with state.sessions() as db:
            values = stored(db, state.settings.secret_key)
        install(state, apply(state.settings, {**values, **env_values()}))
    except SettingsError as e:
        log.error("the stored settings aren't applied: %s", e)
    except Exception:  # noqa: BLE001 - a database without the table yet, or not reachable: keep the environment's
        log.exception("couldn't load the stored settings")


def version_key(state) -> str:
    return f"{state.keys.prefix}:settings:version"


def describe(state, session: Session) -> list[dict]:
    """Every setting as the settings page shows it: its value (a secret's only whether it's set), where it comes
    from (environment, settings or default), the variable that would lock it and its default."""
    env = env_values()
    saved = stored(session, state.settings.secret_key)
    out = []
    for f in FIELDS:
        source = "environment" if f.key in env else "settings" if f.key in saved else "default"
        value = env.get(f.key, saved.get(f.key, f.default))
        item = {"key": f.key, "env": f.env, "source": source, "default": f.default}
        if f.kind == "secret":
            item["value"], item["set"] = None, value is not None
        else:
            item["value"], item["set"] = value, value is not None
        out.append(item)
    return out


def save(state, session: Session, changes: dict[str, Any]) -> Settings:
    """Stores changes (None or "": back to the default; a secret left out stays), checked one by one and together;
    records them in the audit log; applies them here and tells the other instances. ValueError says why not."""
    env = env_values()
    for key in changes:
        if key not in BY_KEY:
            raise ValueError(f"{key}: no such setting")
        if key in env:
            raise ValueError(f"{key}: set by {BY_KEY[key].env} in the environment")
    checked = {}
    for key, value in changes.items():
        try:
            checked[key] = BY_KEY[key].check(value)
        except ValueError as e:
            raise ValueError(f"{key}: {e}") from None
    before = stored(session, state.settings.secret_key)
    after = {k: v for k, v in {**before, **checked}.items() if v is not None}
    try:
        new = apply(state.settings, {**after, **env})
    except SettingsError as e:
        raise ValueError(str(e)) from None
    audited: dict[str, Any] = {}
    for key, value in checked.items():
        old = before.get(key)
        if old == value:
            continue
        f = BY_KEY[key]
        session.execute(delete(m.SettingValue).where(m.SettingValue.key == key))
        if value is not None:
            if f.kind == "secret":
                session.add(
                    m.SettingValue(
                        key=key, secret=crypto.encrypt_value(state.settings.secret_key, "setting", _id(key), value)
                    )
                )
            else:
                session.add(m.SettingValue(key=key, value=value))
        if f.kind == "secret":
            audited[key] = "removed" if value is None else "set" if old is None else "changed"
        elif f.kind == "pem":
            audited[key] = "removed" if value is None else "set" if old is None else "changed"
        else:
            audited[key] = {"old": old, "new": value}
    if audited:
        audit.record(session, "settings.updated", "settings", None, "Settings", audited)
    session.commit()
    install(state, new)
    try:
        state.valkey.incr(version_key(state))
    except Exception:  # noqa: BLE001 - the others pick it up at their next start; this one has it
        log.exception("couldn't tell the other API instances about the new settings")
    return new


class Watcher(threading.Thread):
    """Loads the settings again when another API instance saved them (their version in Valkey changed)."""

    def __init__(self, state, interval: float = 5.0) -> None:
        super().__init__(name="glodrik-settings", daemon=True)
        self.state, self.interval = state, interval
        self.stopping = threading.Event()
        self.seen: bytes | None = None

    def check(self) -> None:
        version = self.state.valkey.get(version_key(self.state))
        if version != self.seen:
            if self.seen is not None or version is not None:
                reload(self.state)
            self.seen = version

    def run(self) -> None:
        try:
            self.seen = self.state.valkey.get(version_key(self.state))
        except Exception:  # noqa: BLE001
            log.exception("couldn't read the settings' version")
        while not self.stopping.wait(self.interval):
            try:
                self.check()
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("couldn't check the settings' version")

    def stop(self) -> None:
        self.stopping.set()
