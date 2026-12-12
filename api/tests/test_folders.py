# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Folders of templates: tree, moves, names, filters."""

from __future__ import annotations

import pytest

from test_resources import api, setup, uid  # noqa: F401 - fixtures


def tmpl(api, setup, name, folder=None, playbook="site.yml"):
    return api.post(
        "/templates",
        {
            "name": name,
            "folder_id": folder,
            "playbook": playbook,
            "limit": "all",
            "project_id": setup["project"]["id"],
            "inventory_id": setup["inv"]["id"],
            "execution_environment_id": setup["template"]["execution_environment_id"],
        },
    )


def test_tree_and_paths(api):
    top = api.post("/folders", {"name": f"Linux {uid()}"})
    sub = api.post("/folders", {"name": "Patching", "parent_id": top["id"]})
    assert sub["path"] == [top["name"], "Patching"] and sub["parent_id"] == top["id"]
    listed = {f["id"]: f for f in api.get("/folders")}
    assert listed[sub["id"]]["path"] == [top["name"], "Patching"]
    assert listed[top["id"]]["template_count"] == 0


def test_names_unique_among_siblings_only(api):
    a = api.post("/folders", {"name": f"A {uid()}"})
    b = api.post("/folders", {"name": f"B {uid()}"})
    api.post("/folders", {"name": "Same", "parent_id": a["id"]})
    api.post("/folders", {"name": "Same", "parent_id": b["id"]})
    api.post("/folders", {"name": "Same", "parent_id": a["id"]}, expect=409)
    api.post("/folders", {"name": a["name"]}, expect=409)  # also at the top level


@pytest.mark.parametrize("bad", ["", "   ", "a/b", "tab\there", "x" * 128])
def test_bad_names_rejected(api, bad):
    api.post("/folders", {"name": bad}, expect=422)


def test_names_are_stripped(api):
    assert api.post("/folders", {"name": f"  Spaced {uid()}  "})["name"].startswith("Spaced")


def test_move_and_no_cycles(api):
    a = api.post("/folders", {"name": f"A {uid()}"})
    b = api.post("/folders", {"name": "B", "parent_id": a["id"]})
    c = api.post("/folders", {"name": "C", "parent_id": b["id"]})
    api.patch(f"/folders/{a['id']}", {"parent_id": c["id"]}, expect=422)
    api.patch(f"/folders/{a['id']}", {"parent_id": a["id"]}, expect=422)
    moved = api.patch(f"/folders/{c['id']}", {"parent_id": None})
    assert moved["path"] == ["C"] and moved["parent_id"] is None
    api.patch(f"/folders/{c['id']}", {"name": f"C {uid()}"})  # free the top-level name "C"
    renamed = api.patch(f"/folders/{b['id']}", {"name": "Bee"})
    assert renamed["path"] == [a["name"], "Bee"]
    api.patch(f"/folders/{b['id']}", {"name": None}, expect=422)


def test_delete_only_empty(api, setup):
    a = api.post("/folders", {"name": f"A {uid()}"})
    b = api.post("/folders", {"name": "B", "parent_id": a["id"]})
    t = tmpl(api, setup, f"t-{uid()}", b["id"])
    api.delete(f"/folders/{a['id']}", expect=409)
    api.delete(f"/folders/{b['id']}", expect=409)
    api.delete(f"/templates/{t['id']}")
    api.delete(f"/folders/{b['id']}")
    api.delete(f"/folders/{a['id']}")
    api.get(f"/folders/{a['id']}", expect=404)


def test_templates_in_folders(api, setup):
    a = api.post("/folders", {"name": f"A {uid()}"})
    b = api.post("/folders", {"name": "B", "parent_id": a["id"]})
    ta = tmpl(api, setup, "deploy", a["id"])
    tb = tmpl(api, setup, "deploy", b["id"])  # same name, other folder
    assert tb["folder_path"] == [a["name"], "B"] and tb["last_job"] is None
    api.post(
        "/templates",
        {
            **{
                k: tb[k]
                for k in (
                    "name",
                    "folder_id",
                    "playbook",
                    "limit",
                    "project_id",
                    "inventory_id",
                    "execution_environment_id",
                )
            }
        },
        expect=409,
    )

    ids = lambda ts: {t["id"] for t in ts}  # noqa: E731
    assert ids(api.get(f"/templates?folder={a['id']}")) == {ta["id"]}
    assert ids(api.get(f"/templates?folder={a['id']}&recursive=true")) == {ta["id"], tb["id"]}
    top = ids(api.get("/templates?folder=top"))
    assert setup["template"]["id"] in top and not top & {ta["id"], tb["id"]}
    api.get("/templates?folder=nope", expect=422)
    assert {a["id"]: 1, b["id"]: 1}.items() <= {f["id"]: f["template_count"] for f in api.get("/folders")}.items()

    moved = api.patch(f"/templates/{tb['id']}", {"folder_id": None})
    assert moved["folder_id"] is None and moved["folder_path"] == []
    api.patch(f"/templates/{ta['id']}", {"folder_id": None}, expect=409)  # "deploy" exists at the top now
    api.patch(f"/templates/{ta['id']}", {"folder_id": "00000000-0000-0000-0000-000000000000"}, expect=422)


def test_search(api, setup):
    a = api.post("/folders", {"name": f"A {uid()}"})
    n = uid()
    t1 = tmpl(api, setup, f"Patch servers {n}", a["id"])
    t2 = tmpl(api, setup, f"other {n}", None, playbook=f"patching/{n}.yml")
    tmpl(api, setup, f"unrelated {uid()}")
    found = api.get(f"/templates?q={n}")
    assert [t["id"] for t in found] == [t2["id"], t1["id"]]  # top level first, then by folder path
    assert {t["id"] for t in api.get(f"/templates?q=PATCH%20SERVERS%20{n}")} == {t1["id"]}
    assert api.get("/templates?q=%25%25%25_") == []  # LIKE wildcards are literal


def test_last_job(api, setup):
    t = setup["template"]
    job = api.post(f"/templates/{t['id']}/launch", {})
    got = api.get(f"/templates/{t['id']}")
    assert got["last_job"]["id"] == job["id"] and got["last_job"]["status"] == "pending"


def test_activity_of_a_folder_and_its_subfolders(api, setup, client):
    import uuid as _uuid
    from datetime import UTC, datetime, timedelta

    from glodrik_api import models as m

    top = api.post("/folders", {"name": f"Activity {uid()}"})
    sub = api.post("/folders", {"name": "Sub", "parent_id": top["id"]})
    a, b = tmpl(api, setup, f"a-{uid()}", top["id"]), tmpl(api, setup, f"b-{uid()}", sub["id"])
    other = tmpl(api, setup, f"c-{uid()}")
    day = datetime(2026, 11, 20, 12, tzinfo=UTC)
    with client.app.state.sessions() as session:
        for t, status in ((a, "successful"), (b, "failed"), (b, "successful"), (other, "successful")):
            session.add(
                m.Job(
                    id=_uuid.uuid4(),
                    kind="playbook",
                    project_id=t["project_id"],
                    organization_id=setup["project"]["organization_id"],
                    team_id=t["team_id"],
                    template_id=t["id"],
                    template_name=t["name"],
                    status=status,
                    created_at=day,
                    finished_at=day + timedelta(seconds=5),
                )
            )
        session.commit()
    q = "start=2026-11-19T00:00:00%2B00:00&end=2026-11-22T00:00:00%2B00:00"
    deep = api.get(f"/templates/activity?{q}&folder={top['id']}&recursive=true")
    assert [(d["day"], d["successful"], d["failed"]) for d in deep] == [("2026-11-20", 2, 1)]
    flat = api.get(f"/templates/activity?{q}&folder={top['id']}")
    assert [(d["successful"], d["failed"]) for d in flat] == [(1, 0)]
    assert api.get(f"/templates/activity?{q}&folder={sub['id']}")[0]["failed"] == 1
