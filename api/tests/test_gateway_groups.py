# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gateway groups (docs: design/credentials-and-jump-hosts.md, "Gateway groups"): a job gets one reachable member
of each group its inventory uses, the one with the fewest running jobs, kept for the job."""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete

from test_resources import WORKER_SRC, api, setup, uid  # noqa: F401 - fixtures
from test_workers import beat


@pytest.fixture
def group(api, setup):  # noqa: F811
    """Two gateways in a group, set on the inventory: hosts with none of their own (or from a group) use it."""
    a = api.post("/gateways", {"name": f"gw-a-{uid()}", "address": "10.5.0.1"})
    b = api.post("/gateways", {"name": f"gw-b-{uid()}", "address": "10.5.0.2"})
    g = api.post("/gateways", {"name": f"pool-{uid()}", "kind": "group", "member_ids": [a["id"], b["id"]]})
    api.patch(f"/inventories/{setup['inv']['id']}", {"gateway_id": g["id"]})
    api.post(f"/inventories/{setup['inv']['id']}/hosts", {"name": "lone", "address": "10.2.0.50"})
    return {"a": a, "b": b, "group": g}


def _spec(api, client, worker, setup, assigned: str | None = "w") -> tuple[dict, dict]:  # noqa: F811
    from glodrik_api import models as m

    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    with client.app.state.sessions() as s:
        s.get(m.Job, uuid.UUID(job["id"])).assigned_worker = assigned
        s.commit()
    r = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker)
    return job, r.json() if r.status_code == 200 else {"error": r.status_code, "detail": r.json()["detail"]}


def _checks(client, worker, **up: bool) -> None:
    """Worker w's latest checks of these gateways (ids)."""
    beat(
        client,
        worker,
        "w",
        role="all",
        gateway_checks=[
            {"gateway_id": gid, "ok": ok, "error": None if ok else "connection refused"} for gid, ok in up.items()
        ],
    )


@pytest.fixture
def clean_checks(client, group):
    yield
    from glodrik_api import models as m

    ids = [uuid.UUID(group[k]["id"]) for k in ("a", "b")]
    with client.app.state.sessions() as s:
        s.execute(delete(m.GatewayCheck).where(m.GatewayCheck.gateway_id.in_(ids)))
        s.commit()


def test_group_fields(api, setup, group):  # noqa: F811
    g, a, b = group["group"], group["a"], group["b"]
    assert (g["kind"], g["address"], g["port"], g["via_id"]) == ("group", None, None, None)
    assert g["member_ids"] == [a["id"], b["id"]] and a["kind"] == "gateway" and a["member_ids"] == []
    assert api.get(f"/inventories/{setup['inv']['id']}")["gateway_id"] == g["id"]
    pool = {"name": f"x-{uid()}", "kind": "group", "member_ids": [a["id"]]}
    api.post("/gateways", {**pool, "address": "10.5.0.9"}, expect=422)  # its members have the address
    api.post("/gateways", {**pool, "via_id": a["id"]}, expect=422)
    api.post("/gateways", {**pool, "member_ids": []}, expect=422)
    r = api.post("/gateways", {**pool, "member_ids": [g["id"]]}, expect=422)  # groups don't nest
    assert "is a group itself" in str(r)
    api.post("/gateways", {"name": f"x-{uid()}", "member_ids": [a["id"]], "address": "10.5.0.9"}, expect=422)
    api.post("/gateways", {"name": f"x-{uid()}", "kind": "gateway"}, expect=422)  # no address
    api.post("/gateways", {**pool, "member_ids": [str(uuid.uuid4())]}, expect=422)
    # Members change; a member stays while it's in a group.
    assert api.patch(f"/gateways/{g['id']}", {"member_ids": [b["id"]]})["member_ids"] == [b["id"]]
    api.patch(f"/gateways/{g['id']}", {"member_ids": []}, expect=422)
    api.patch(f"/gateways/{g['id']}", {"address": "10.5.0.9"}, expect=422)
    r = api.delete(f"/gateways/{b['id']}", expect=409)
    assert "in a gateway group" in r["detail"]
    api.delete(f"/gateways/{a['id']}")


def test_via_a_group_and_loops(api, setup, group):  # noqa: F811
    """A gateway may be reached through a group; no way through leads back."""
    a, g = group["a"], group["group"]
    inner = api.post("/gateways", {"name": f"inner-{uid()}", "address": "10.6.0.1", "via_id": g["id"]})
    assert inner["via_id"] == g["id"]
    api.patch(f"/gateways/{a['id']}", {"via_id": inner["id"]}, expect=422)
    api.patch(f"/gateways/{a['id']}", {"via_id": g["id"]}, expect=422)


def test_spec_uses_one_member(api, client, worker, setup, group, clean_checks):  # noqa: F811
    """The spec names the picked member, never the group; fetched again it's the same; the certificate may
    open what's behind it."""
    from glodrik_api import jobspec
    from glodrik_api import models as m

    a, b, g = group["a"], group["b"], group["group"]
    inner = api.post("/gateways", {"name": f"inner-{uid()}", "address": "10.6.0.1", "via_id": g["id"]})
    hosts = f"/inventories/{setup['inv']['id']}/hosts"
    api.post(hosts, {"name": "deep", "address": "10.7.0.1", "gateway_id": inner["id"]})
    job, spec = _spec(api, client, worker, setup)
    picked = spec["inventory"]["gateway"]
    assert picked in (a["id"], b["id"]) and g["id"] not in spec["gateways"]
    assert spec["inventory"]["hosts"]["lone"]["gateway"] is None  # from the inventory, in the worker
    assert spec["inventory"]["groups"]["backend"]["gateway"] == setup["dmz"]["id"]
    assert spec["gateways"][inner["id"]]["gateway"] == picked  # reached through the same pick
    assert spec["gateways"][picked]["address"].startswith("10.5.0.")
    for _ in range(3):
        again = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
        assert again["inventory"]["gateway"] == picked
    with client.app.state.sessions() as s:
        j = s.get(m.Job, uuid.UUID(job["id"]))
        assert j.gateway_picks == {g["id"]: picked}
        allowed = jobspec.allowed_destinations(s, j)
    assert "10.6.0.1:2222" in allowed and f"{spec['gateways'][picked]['address']}:2222" not in allowed


def test_pick_skips_members_down(api, client, worker, setup, group, clean_checks):  # noqa: F811
    """Members the worker's latest checks find down aren't picked; with none up the job fails, saying why."""
    a, b = group["a"], group["b"]
    _checks(client, worker, **{a["id"]: False, b["id"]: True})
    for _ in range(4):
        assert _spec(api, client, worker, setup)[1]["inventory"]["gateway"] == b["id"]
    _checks(client, worker, **{a["id"]: False, b["id"]: False})
    _, r = _spec(api, client, worker, setup)
    assert r["error"] == 409
    assert "no member is reachable from worker w" in r["detail"] and "connection refused" in r["detail"]
    assert a["name"] in r["detail"] and b["name"] in r["detail"]


def test_pick_spreads_running_jobs(api, client, worker, setup, group, clean_checks):  # noqa: F811
    """Of the members up, the one with the fewest running jobs."""
    from glodrik_api import models as m

    a, b = group["a"], group["b"]
    running = []
    try:
        for _ in range(4):
            job, spec = _spec(api, client, worker, setup)
            running.append(job["id"])
            with client.app.state.sessions() as s:
                s.get(m.Job, uuid.UUID(job["id"])).status = "running"
                s.commit()
        with client.app.state.sessions() as s:
            picks = [s.get(m.Job, uuid.UUID(j)).gateway_picks[group["group"]["id"]] for j in running]
        assert sorted(picks) == sorted([a["id"], a["id"], b["id"], b["id"]])
    finally:
        with client.app.state.sessions() as s:
            for j in running:
                s.get(m.Job, uuid.UUID(j)).status = "canceled"
            s.commit()


def test_group_state_and_dispatch(api, client, worker, setup, group, clean_checks):  # noqa: F811
    """A group is ok when its members are, warning when some are down, down when all are; a worker reaches it while
    one member is up."""
    from glodrik_api import gateway_checks
    from glodrik_api import models as m

    a, b, g = group["a"], group["b"], group["group"]

    def status() -> str:
        return next(x for x in api.get("/topology")["gateways"] if x["id"] == g["id"])["status"]

    def unreachable() -> bool:
        with client.app.state.sessions() as s:
            w = s.query(m.Worker).filter_by(name="w").one()
            return gateway_checks.unreachable(s, w, {uuid.UUID(g["id"])}, datetime.now(UTC))

    assert status() == "off"
    gws = next(x for x in api.get("/topology")["gateways"] if x["id"] == g["id"])
    assert gws["kind"] == "group" and gws["member_ids"] == [a["id"], b["id"]] and gws["hosts"] == 1  # lone
    with client.app.state.sessions() as s:
        assert uuid.UUID(g["id"]) not in {t.id for t in gateway_checks.targets(s)}
    _checks(client, worker, **{a["id"]: True, b["id"]: True})
    assert (status(), unreachable()) == ("ok", False)
    _checks(client, worker, **{a["id"]: False, b["id"]: True})
    assert (status(), unreachable()) == ("warning", False)
    _checks(client, worker, **{a["id"]: False, b["id"]: False})
    assert (status(), unreachable()) == ("down", True)


@pytest.mark.skipif(not WORKER_SRC.exists(), reason="worker/ not checked out next to api/")
def test_group_spec_accepted_by_worker(api, client, worker, setup, group, clean_checks):  # noqa: F811
    """The worker gives hosts without a gateway of their own the inventory's: the picked member."""
    _, spec = _spec(api, client, worker, setup)
    sys.path.insert(0, str(WORKER_SRC))
    try:
        from glodrik_worker.spec import parse, resolve
    finally:
        sys.path.remove(str(WORKER_SRC))
    parsed = parse(spec)
    assert resolve(parsed, "lone")[1].name == spec["inventory"]["gateway"]
    assert resolve(parsed, "delegate")[1].name == setup["dmz"]["id"]
