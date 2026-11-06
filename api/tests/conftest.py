"""Tests run against the dev PostgreSQL and Valkey (sindri-deploy/dev/dev.py up).

Each test session creates its own database and drops it afterwards.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from sindri_api.app import create_app
from sindri_api.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
DEV_ENV = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "sindri-dev" / "env"


def dev_env() -> dict[str, str]:
    if not DEV_ENV.exists():
        pytest.exit(f"{DEV_ENV} not found: run sindri-deploy/dev/dev.py up first", returncode=2)
    return dict(line.split("=", 1) for line in DEV_ENV.read_text().splitlines() if "=" in line)


@pytest.fixture(scope="session")
def database_url() -> str:
    base = make_url(dev_env()["SINDRI_DATABASE_URL"])
    name = f"sindri_test_{uuid.uuid4().hex[:8]}"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["url"] = url
    command.upgrade(cfg, "head")
    yield url
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def settings(database_url, monkeypatch_session) -> Settings:
    for k, v in dev_env().items():
        monkeypatch_session.setenv(k, v)
    monkeypatch_session.setenv("SINDRI_DATABASE_URL", database_url)
    return Settings.from_env()


@pytest.fixture(scope="session")
def monkeypatch_session():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


@pytest.fixture(scope="session")
def client(settings) -> TestClient:
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture(scope="session")
def admin(settings) -> dict:
    return {"Authorization": f"Bearer {settings.admin_token}"}


@pytest.fixture(scope="session")
def worker(settings) -> dict:
    return {"Authorization": f"Bearer {settings.worker_token}"}
