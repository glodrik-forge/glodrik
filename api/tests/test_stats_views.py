# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The stats views (migration 0026): a read-only interface for an operator's own tools. A login role made a
member of glodrik_stats reads every view, for every organization, and nothing else."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from test_resources import api, ee_for, setup  # noqa: F401 - fixtures

VIEWS = (
    "jobs",
    "job_hosts",
    "job_tasks",
    "job_modules",
    "task_results",
    "templates",
    "folders",
    "inventories",
    "organizations",
    "teams",
)
PASSWORD = "x" * 20


@pytest.fixture
def reader(client):
    """A login role in glodrik_stats, as an operator would make one for their BI tool."""
    name = f"glodrik_test_reader_{uuid.uuid4().hex[:8]}"
    with client.app.state.engine.begin() as c:
        c.execute(text(f"CREATE ROLE {name} LOGIN PASSWORD '{PASSWORD}' IN ROLE glodrik_stats"))
    yield name
    with client.app.state.engine.begin() as c:
        c.execute(text(f"DROP ROLE {name}"))


def as_role(client, role, sql):
    url = make_url(client.app.state.engine.url.render_as_string(hide_password=False))
    engine = create_engine(url.set(username=role, password=PASSWORD))
    try:
        with engine.connect() as c:
            return c.execute(text(sql)).all()
    finally:
        engine.dispose()


def test_a_reader_sees_every_organization(api, client, setup, reader, tmp_path):
    job_a = api.post(f"/templates/{setup['template']['id']}/launch", {})
    org_b = api.post("/organizations", {"name": f"B {uuid.uuid4().hex[:6]}"})
    team_b = api.post("/teams", {"organization_id": org_b["id"], "name": "Ops"})
    inv = api.post("/inventories", {"name": "inv", "team_id": team_b["id"]})
    proj = api.post("/projects", {"name": "p", "path": str(tmp_path), "team_id": team_b["id"]})
    t = api.post(
        "/templates",
        {
            "name": "t",
            "team_id": team_b["id"],
            "project_id": proj["id"],
            "inventory_id": inv["id"],
            "playbook": "site.yml",
            "limit": "all",
            "execution_environment_id": ee_for(api, inv["id"]),
        },
    )
    job_b = api.post(f"/templates/{t['id']}/launch", {})
    jobs = {r[0] for r in as_role(client, reader, "SELECT id::text FROM stats.jobs")}
    assert {job_a["id"], job_b["id"]} <= jobs
    for view in VIEWS:
        as_role(client, reader, f"SELECT * FROM stats.{view} LIMIT 1")


def test_a_reader_reads_nothing_else(client, reader):
    for sql in ("SELECT * FROM public.jobs", "SELECT * FROM public.credentials", "SELECT * FROM public.audit_log"):
        with pytest.raises(Exception, match="permission denied"):
            as_role(client, reader, sql)
