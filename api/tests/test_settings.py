# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Installation-wide settings on the settings page (settings.FIELDS, settings_store.py; docs: design/settings.md)."""

import base64
import os

import pytest
from sqlalchemy import delete

from conftest import VERSION, sign_in
from glodrik_api import models as m
from glodrik_api import settings_store
from glodrik_api.settings import Settings, SettingsError, env_values
from test_oidc import fake  # noqa: F401 - fixture
from test_resources import api, setup  # noqa: F401 - fixtures
from test_users import PASSWORD, make_user  # noqa: F401 - fixture

SSO_ENV = (
    "GLODRIK_OIDC_ISSUER",
    "GLODRIK_OIDC_CLIENT_ID",
    "GLODRIK_OIDC_CLIENT_SECRET",
    "GLODRIK_OIDC_NAME",
    "GLODRIK_OIDC_ADMIN_GROUPS",
    "GLODRIK_OIDC_CA_FILE",
)


@pytest.fixture
def clean(client):
    """Leaves no stored setting behind, and the app on the environment's settings again."""
    yield
    state = client.app.state
    with state.sessions() as db:
        db.execute(delete(m.SettingValue))
        db.commit()
    settings_store.reload(state)


def by_key(r) -> dict:
    return {x["key"]: x for x in r["settings"]}


def test_who_and_what(api, client, make_user, clean):
    """System admins see every setting with where it comes from; others don't see them at all."""
    got = by_key(api.get("/settings"))
    assert got["event_retention_days"] == {
        "key": "event_retention_days",
        "env": "GLODRIK_EVENT_RETENTION_DAYS",
        "source": "default",
        "value": 90,
        "set": True,
        "default": 90,
    }
    # The tests' environment sets this one: shown, locked.
    assert got["worker_offline_seconds"]["source"] == "environment" and got["worker_offline_seconds"]["value"] == 86400
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    assert client.get("/api/settings", headers=headers).status_code == 403
    assert client.patch("/api/settings", json={"date_format": "eu"}, headers=headers).status_code == 403


def test_saved_applied_audited_and_reset(api, client, clean):
    """A saved setting applies at once (here: how /me says dates read), is in the audit log, and goes back to its
    default when emptied. The environment's are refused, as are values out of range."""
    got = by_key(api.patch("/settings", {"date_format": "eu", "event_retention_days": 30}))
    assert (got["date_format"]["value"], got["date_format"]["source"]) == ("eu", "settings")
    assert api.get("/me")["date_format"] == "eu"
    assert client.app.state.settings.event_retention_days == 30
    entry = api.get("/audit?action=settings.updated&limit=1")["items"][0]
    assert entry["changes"]["date_format"] == {"old": None, "new": "eu"}
    got = by_key(api.patch("/settings", {"date_format": ""}))
    assert (got["date_format"]["value"], got["date_format"]["source"]) == ("iso", "default")
    assert api.get("/me")["date_format"] == "iso"
    for body, why in (
        ({"worker_offline_seconds": 120}, "GLODRIK_WORKER_OFFLINE_SECONDS"),
        ({"event_retention_days": -1}, "between 0 and 3650"),
        ({"event_retention_days": 1.5}, "whole number"),
        ({"date_format": "de"}, "one of iso"),
        ({"nonsense": 1}, "no such setting"),
    ):
        r = api.patch("/settings", body, expect=422)
        assert why in r["detail"], (body, r)


def test_other_instances_follow(api, client, clean):
    """Another API instance's save reaches this one through the version in Valkey."""
    state = client.app.state
    watcher = settings_store.Watcher(state)
    watcher.seen = state.valkey.get(settings_store.version_key(state))
    with state.sessions() as db:
        db.add(m.SettingValue(key="commit_retention_days", value=12))
        db.commit()
    watcher.check()
    assert state.settings.commit_retention_days == 90  # no new version: nothing to load
    state.valkey.incr(settings_store.version_key(state))
    watcher.check()
    assert state.settings.commit_retention_days == 12


def test_single_sign_on(api, client, fake, monkeypatch, clean):  # noqa: F811
    """Single sign-on set on the page: checked against the provider first, complete or refused, the secret
    never returned; emptying the issuer turns it off."""
    for k in SSO_ENV:
        monkeypatch.delenv(k, raising=False)
    checked = api.post("/settings/sso-check", {"issuer": fake.base}, expect=200)
    assert checked["issuer"] == fake.base and checked["token_endpoint"]
    assert "can't be reached" in api.post("/settings/sso-check", {"issuer": "http://127.0.0.1:9"}, expect=422)["detail"]
    r = api.patch("/settings", {"oidc_issuer": fake.base}, expect=422)
    assert "client ID and the client secret" in r["detail"]
    got = by_key(
        api.patch(
            "/settings",
            {
                "oidc_issuer": fake.base,
                "oidc_client_id": "glodrik",
                "oidc_client_secret": "s3cret",
                "oidc_name": "Keycloak",
                "oidc_admin_groups": ["ops", "admins"],
            },
        )
    )
    assert got["oidc_client_secret"]["value"] is None and got["oidc_client_secret"]["set"] is True
    assert got["oidc_admin_groups"]["value"] == ["admins", "ops"]
    p = client.app.state.oidc
    assert p is not None and p.settings.client_secret == "s3cret" and p.settings.name == "Keycloak"
    entry = api.get("/audit?action=settings.updated&limit=1")["items"][0]
    assert entry["changes"]["oidc_client_secret"] == "set" and "s3cret" not in str(entry)
    # Leaving the secret out keeps it.
    api.patch("/settings", {"oidc_name": "Our Keycloak"})
    assert client.app.state.oidc.settings.client_secret == "s3cret"
    api.patch("/settings", {"oidc_issuer": ""})
    assert client.app.state.oidc is None


def test_mask_patterns(api, setup, client, worker, clean):
    """Masking patterns, one per line in GLODRIK_MASK_PATTERNS, are checked as Python compiles them and reach every
    job's spec; one that matches empty text would mask everywhere."""
    assert api.get("/settings") and by_key(api.get("/settings"))["mask_patterns"]["value"] == []
    got = by_key(api.patch("/settings", {"mask_patterns": [r"CUST-\d{6}", r"pin (\d{4})"]}))
    assert got["mask_patterns"]["value"] == [r"CUST-\d{6}", r"pin (\d{4})"]
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["mask_patterns"] == [r"CUST-\d{6}", r"pin (\d{4})"]
    assert "matches empty text" in api.patch("/settings", {"mask_patterns": ["x*"]}, expect=422)["detail"]
    assert "mask_patterns" in api.patch("/settings", {"mask_patterns": ["("]}, expect=422)["detail"]
    from glodrik_api.settings import BY_KEY

    assert BY_KEY["mask_patterns"].parse_env("a,b\nc") == ["a,b", "c"]


def test_otlp_endpoint(api, client, settings, clean):
    """The OpenTelemetry endpoint and headers: headers checked and never returned; workers get both with their
    heartbeat answer."""
    assert "key=value" in api.patch("/settings", {"otlp_headers": "no-equals-sign"}, expect=422)["detail"]
    got = by_key(
        api.patch(
            "/settings", {"otlp_endpoint": "http://collector:4318", "otlp_headers": "Authorization=Bearer%20t0ken"}
        )
    )
    assert got["otlp_endpoint"]["value"] == "http://collector:4318"
    assert got["otlp_headers"]["value"] is None and got["otlp_headers"]["set"] is True
    worker = {"Authorization": f"Bearer {settings.worker_token}"}
    answer = client.post(
        "/api/internal/workers/w/heartbeat", json={"role": "all", "version": VERSION}, headers=worker
    ).json()
    assert answer["telemetry"] == {"endpoint": "http://collector:4318", "headers": "Authorization=Bearer%20t0ken"}
    api.patch("/settings", {"otlp_endpoint": "", "otlp_headers": ""})
    answer = client.post(
        "/api/internal/workers/w/heartbeat", json={"role": "all", "version": VERSION}, headers=worker
    ).json()
    assert answer["telemetry"] == {"endpoint": None, "headers": None}


def test_about(client, make_user):
    """Glodrik's version for every signed-in user; nobody else."""
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    r = client.get("/api/about", headers=headers)
    assert r.status_code == 200 and r.json()["version"]
    assert client.get("/api/about").status_code == 401


# --- secrets from files -------------------------------------------------------------


def test_secrets_from_files(monkeypatch, tmp_path, settings):
    values = {}
    for name in ("GLODRIK_DATABASE_URL", "GLODRIK_VALKEY_URL", "GLODRIK_WORKER_TOKEN", "GLODRIK_SECRET_KEY"):
        values[name] = os.environ[name]
        (tmp_path / name).write_text(values[name] + "\n")
        monkeypatch.delenv(name)
        monkeypatch.setenv(f"{name}_FILE", str(tmp_path / name))
    monkeypatch.delenv("GLODRIK_OIDC_CLIENT_SECRET", raising=False)
    (tmp_path / "oidc").write_text("from a file\n")
    monkeypatch.setenv("GLODRIK_OIDC_CLIENT_SECRET_FILE", str(tmp_path / "oidc"))

    got = Settings.from_env()
    assert got.database_url == values["GLODRIK_DATABASE_URL"]
    assert got.valkey_url == values["GLODRIK_VALKEY_URL"]
    assert got.worker_token == values["GLODRIK_WORKER_TOKEN"]
    assert got.secret_key == base64.b64decode(values["GLODRIK_SECRET_KEY"])
    assert env_values()["oidc_client_secret"] == "from a file"


def test_secret_file_problems_are_named(monkeypatch, tmp_path, settings):
    path = tmp_path / "token"
    monkeypatch.setenv("GLODRIK_WORKER_TOKEN_FILE", str(path))
    with pytest.raises(SettingsError, match="GLODRIK_WORKER_TOKEN and GLODRIK_WORKER_TOKEN_FILE are both set"):
        Settings.from_env()
    monkeypatch.delenv("GLODRIK_WORKER_TOKEN")
    with pytest.raises(SettingsError, match="GLODRIK_WORKER_TOKEN_FILE: .*No such file"):
        Settings.from_env()
    path.write_text("\n")
    with pytest.raises(SettingsError, match="is empty"):
        Settings.from_env()
    monkeypatch.delenv("GLODRIK_WORKER_TOKEN_FILE")
    with pytest.raises(SettingsError, match="GLODRIK_WORKER_TOKEN is not set"):
        Settings.from_env()


def test_library_bucket(monkeypatch, tmp_path, settings):
    for name in [k for k in os.environ if k.startswith("GLODRIK_LIBRARY_S3_")]:
        monkeypatch.delenv(name)
    assert Settings.from_env().library_s3 is None

    monkeypatch.setenv("GLODRIK_LIBRARY_S3_BUCKET", "library")
    monkeypatch.setenv("GLODRIK_LIBRARY_S3_ENDPOINT", "https://s3.example.com")
    monkeypatch.setenv("GLODRIK_LIBRARY_S3_ACCESS_KEY", "access")
    with pytest.raises(SettingsError, match="go together"):
        Settings.from_env()
    (tmp_path / "secret").write_text("secret\n")
    monkeypatch.setenv("GLODRIK_LIBRARY_S3_SECRET_KEY_FILE", str(tmp_path / "secret"))
    got = Settings.from_env().library_s3
    assert got is not None
    assert (got.bucket, got.endpoint, got.access_key, got.secret_key) == (
        "library",
        "https://s3.example.com",
        "access",
        "secret",
    )
    assert "secret" not in repr(got)
