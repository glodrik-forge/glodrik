"""The stats views per organization (migration 0009, grafana.py): the boundary Grafana can't bypass."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from sindri_api import grafana
from sindri_api import models as m
from test_resources import api, setup  # noqa: F401 - fixtures


@pytest.fixture
def two_orgs(api, client, setup, tmp_path):
    """The default organization with a job (from setup), and a second one with its own job."""
    job_a = api.post(f"/templates/{setup['template']['id']}/launch", {})
    org_b = api.post("/organizations", {"name": f"B {uuid.uuid4().hex[:6]}"})
    team_b = api.post("/teams", {"organization_id": org_b["id"], "name": "Ops"})
    inv = api.post("/inventories", {"name": "inv", "team_id": team_b["id"]})
    api.post(f"/inventories/{inv['id']}/hosts", {"name": "h", "address": "192.0.2.1"})
    proj = api.post("/projects", {"name": "p", "path": str(tmp_path), "team_id": team_b["id"]})
    t = api.post("/templates", {"name": "t", "team_id": team_b["id"], "project_id": proj["id"],
                                "inventory_id": inv["id"], "playbook": "site.yml", "ee_image": "ee"})
    job_b = api.post(f"/templates/{t['id']}/launch", {})
    roles = []
    with client.app.state.sessions() as db:
        for org_id in (setup["inv"]["organization_id"], org_b["id"]):
            name = grafana.role_name(uuid.UUID(org_id))
            db.merge(m.GrafanaOrg(organization_id=uuid.UUID(org_id), role_name=name))
            grafana.ensure_role(db, name, "x" * 20)
            roles.append(name)
        db.commit()
    yield {"a": job_a, "b": job_b, "roles": roles, "org_b": org_b}
    with client.app.state.sessions() as db:
        for name in roles:
            db.execute(text("DELETE FROM grafana_orgs WHERE role_name = :r"), {"r": name})
            grafana.drop_role(db, name)
        db.commit()


VIEWS = ("jobs", "job_hosts", "job_tasks", "job_modules", "task_results", "templates", "folders", "inventories",
         "organizations", "teams")


def as_role(client, role, sql, **params):
    """Logged in as the role, as Grafana is (SET ROLE from the superuser would allow more)."""
    url = make_url(str(client.app.state.engine.url.render_as_string(hide_password=False)))
    engine = create_engine(url.set(username=role, password="x" * 20))
    try:
        with engine.connect() as c:
            result = None
            for statement in sql.split(";"):
                result = c.execute(text(statement), params)
            return result.all()
    finally:
        engine.dispose()


def test_each_organization_sees_only_itself(client, two_orgs):
    role_a, role_b = two_orgs["roles"]
    jobs_a = {r[0] for r in as_role(client, role_a, "SELECT id::text FROM stats.jobs")}
    jobs_b = {r[0] for r in as_role(client, role_b, "SELECT id::text FROM stats.jobs")}
    assert two_orgs["a"]["id"] in jobs_a and two_orgs["b"]["id"] not in jobs_a
    assert jobs_b == {two_orgs["b"]["id"]}
    assert [r[0] for r in as_role(client, role_b, "SELECT name FROM stats.organizations")] == [two_orgs["org_b"]["name"]]
    for view in VIEWS:  # nothing of the other organization in any view
        rows = as_role(client, role_b, f"SELECT * FROM stats.{view}")
        assert all(two_orgs["a"]["id"] not in map(str, r) for r in rows), view


def test_roles_cant_get_around_it(client, two_orgs):
    role_b = two_orgs["roles"][1]
    for sql in ("SELECT * FROM public.jobs", "SELECT * FROM public.grafana_orgs", "SELECT * FROM public.credentials",
                "SET ROLE sindri_stats_all", f"SET ROLE {two_orgs['roles'][0]}"):
        with pytest.raises(Exception, match="permission denied"):
            as_role(client, role_b, sql)
    # Its parent role has no organization: switching to it shows nothing.
    assert as_role(client, role_b, "SET ROLE sindri_stats; SELECT count(*) FROM stats.jobs") == [(0,)]


def test_role_names_are_checked():
    with pytest.raises(ValueError):
        grafana.drop_role(None, "postgres")
    with pytest.raises(ValueError):
        grafana.ensure_role(None, "sindri_stats_o_x; DROP TABLE jobs", "pw")
