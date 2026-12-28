# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests run against the dev PostgreSQL and Valkey (dev/dev.py up).

Each test session creates its own database and Valkey prefix and drops them afterwards, so sessions run side by
side: pytest -n auto runs one per CPU (pytest-xdist), as CI does.
"""

from __future__ import annotations

import os
import subprocess
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from glodrik_api import topology
from glodrik_api.app import create_app
from glodrik_api.settings import Settings

# What real workers report with their heartbeat: only workers of the API's version get work.
VERSION = topology.version()

ROOT = Path(__file__).resolve().parents[1]
DEV_ENV = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "glodrik-dev" / "env"


def dev_env() -> dict[str, str]:
    if not DEV_ENV.exists():
        pytest.exit(f"{DEV_ENV} not found: run dev/dev.py up first", returncode=2)
    return dict(line.split("=", 1) for line in DEV_ENV.read_text().splitlines() if "=" in line)


@contextmanager
def throwaway_database(revision: str = "head") -> Iterator[str]:
    """The URL of a new database, migrated to the revision and dropped afterwards."""
    base = make_url(dev_env()["GLODRIK_DATABASE_URL"])
    name = f"glodrik_test_{uuid.uuid4().hex[:8]}"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["url"] = url
    # One migration at a time across parallel sessions: migrations create and drop roles, which belong to the
    # whole server, not the session's database.
    with admin.connect() as c:
        c.execute(text("SELECT pg_advisory_lock(hashtext('glodrik.test_migrations'))"))
        try:
            command.upgrade(cfg, revision)
        finally:
            c.execute(text("SELECT pg_advisory_unlock(hashtext('glodrik.test_migrations'))"))
    yield url
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    with throwaway_database() as url:
        yield url


@pytest.fixture(scope="session")
def settings(database_url, monkeypatch_session, tmp_path_factory) -> Settings:
    for k, v in dev_env().items():
        monkeypatch_session.setenv(k, v)
    # No built-in execution environment, whatever the environment has (test_environments.py sets it itself).
    monkeypatch_session.delenv("GLODRIK_MANAGEMENT_EE", raising=False)
    monkeypatch_session.setenv("GLODRIK_DATABASE_URL", database_url)
    # Own queue and event stream, apart from a dev instance on the same Valkey.
    monkeypatch_session.setenv("GLODRIK_VALKEY_PREFIX", f"glodrik-test-{uuid.uuid4().hex[:8]}")
    # Tests summarize and expire jobs themselves, without a background thread racing them.
    monkeypatch_session.setenv("GLODRIK_MAINTENANCE_INTERVAL", "0")
    # Tests move updates on themselves (updates.tick).
    monkeypatch_session.setenv("GLODRIK_UPDATE_INTERVAL", "0")
    # The test worker "w" (below) heartbeats once and stays online for the whole session.
    monkeypatch_session.setenv("GLODRIK_WORKER_OFFLINE_SECONDS", "86400")
    # A throwaway CA for gateway certificates.
    key = tmp_path_factory.mktemp("ca") / "user_ca"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    monkeypatch_session.setenv("GLODRIK_CA_KEY", str(key))
    monkeypatch_session.setenv("GLODRIK_LIBRARY_DIR", str(tmp_path_factory.mktemp("library")))
    return Settings.from_env()


@pytest.fixture(scope="session")
def valkey_client(settings):
    import valkey

    v = valkey.Valkey.from_url(settings.valkey_url)
    yield v
    for key in v.scan_iter(f"{settings.valkey_prefix}:*"):
        v.delete(key)


@pytest.fixture(scope="session")
def monkeypatch_session():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


@pytest.fixture(scope="session", autouse=True)
def _cheap_password_hashing(monkeypatch_session):
    """Argon2id with the least work: tests create and sign in many users, and the real profile (64 MiB, 3 passes)
    costs about 30 ms each time. The format and the checks stay the same."""
    from argon2 import PasswordHasher

    from glodrik_api import auth

    monkeypatch_session.setattr(auth, "_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))


@pytest.fixture(scope="session", autouse=True)
def _one_dispatch_at_a_time(monkeypatch_session):
    """The dispatcher thread and a request's own dispatch skip the jobs the other has locked, so a launch could
    answer before its job has a worker or a reason. Tests read both from the answer: here one waits for the other."""
    from glodrik_api import dispatch

    real, lock = dispatch.dispatch, threading.RLock()

    def locked(*args, **kwargs):
        with lock:
            return real(*args, **kwargs)

    monkeypatch_session.setattr(dispatch, "dispatch", locked)


@pytest.fixture(scope="session")
def client(settings) -> TestClient:
    with TestClient(create_app(settings)) as c:
        yield c


ADMIN_PASSWORD = "admin-password-for-tests"


@pytest.fixture(scope="session")
def admin_user(client, database_url) -> dict:
    """An admin, created in the database as `python -m glodrik_api ensure-admin` does."""
    from sqlalchemy.orm import Session

    from glodrik_api import auth
    from glodrik_api import models as m

    engine = create_engine(database_url)
    with Session(engine) as db:
        user = m.User(
            id=uuid.uuid4(),
            username="admin",
            name="Admin",
            email="",
            password_hash=auth.hash_password(ADMIN_PASSWORD),
            is_admin=True,
        )
        db.add(user)
        db.commit()
        out = {"id": str(user.id), "username": user.username}
    engine.dispose()
    return out


def sign_in(client, username: str, password: str) -> dict:
    """Authorization header for a new session."""
    r = client.post("/api/session", json={"username": username, "password": password})
    assert r.status_code == 201, r.text
    client.cookies.clear()  # the UI's session cookie: the tests sign their requests with the header
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(autouse=True)
def _no_session_cookie(client):
    """The shared client keeps no UI session cookie between tests (test_session_cookie covers it)."""
    client.cookies.clear()
    yield
    client.cookies.clear()


@pytest.fixture(scope="session")
def admin(client, admin_user) -> dict:
    return sign_in(client, "admin", ADMIN_PASSWORD)


@pytest.fixture(scope="session")
def worker(settings, client) -> dict:
    """The worker token, with the worker "w" (all jobs) registered: jobs are dispatched to it."""
    headers = {"Authorization": f"Bearer {settings.worker_token}"}
    r = client.post("/api/internal/workers/w/heartbeat", json={"role": "all", "version": VERSION}, headers=headers)
    assert r.status_code == 200, r.text
    return headers


@pytest.fixture(scope="session", autouse=True)
def _registered_worker(worker):
    """Every test session has the worker "w", whether or not a test asks for the token."""


@pytest.fixture(scope="session")
def default_team(client, admin) -> dict:
    """The team "Default" in the organization "Default", which the migration creates."""
    orgs = client.get("/api/organizations", headers=admin).json()
    org = next(o for o in orgs if o["name"] == "Default")
    teams = client.get(f"/api/teams?organization={org['id']}", headers=admin).json()
    return next(t for t in teams if t["name"] == "Default")
