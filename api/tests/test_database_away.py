# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""While the database is away, as during a failover of PostgreSQL, the API answers 503 (app.py)."""

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError, IntegrityError, InternalError, OperationalError
from sqlalchemy.orm import sessionmaker

from glodrik_api.app import create_app, database_away, database_error


def test_no_database_is_a_503(settings, admin):
    # Not started: it shares the other tests' database until its sessions get one that doesn't answer.
    client = TestClient(create_app(settings), raise_server_exceptions=False)
    away = create_engine("postgresql+psycopg://glodrik:secret@127.0.0.1:1/glodrik")
    client.app.state.sessions = sessionmaker(away)
    r = client.get("/api/jobs", headers=admin)
    assert (r.status_code, r.json()) == (503, {"detail": "The database can't be reached at the moment"})


@pytest.mark.parametrize(
    ("wrapper", "error", "away"),
    [
        (OperationalError, psycopg.OperationalError("connection refused"), True),
        (OperationalError, psycopg.errors.AdminShutdown("terminating connection"), True),
        (OperationalError, psycopg.errors.CannotConnectNow("the database system is starting up"), True),
        (InternalError, psycopg.errors.ReadOnlySqlTransaction("cannot execute UPDATE"), True),
        (OperationalError, psycopg.errors.DeadlockDetected("deadlock detected"), False),
        (OperationalError, psycopg.errors.QueryCanceled("canceling statement due to statement timeout"), False),
        (IntegrityError, psycopg.errors.UniqueViolation("duplicate key"), False),
    ],
)
def test_which_errors_mean_that_it_is_away(wrapper, error, away):
    exc = wrapper("select 1", {}, error)
    assert database_away(exc) is away
    if not away:
        with pytest.raises(DBAPIError):
            database_error(None, exc)
