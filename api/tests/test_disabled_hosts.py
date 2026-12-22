# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Disabled hosts: switched off by hand, also sourced ones, or by a source's enabled variable; jobs leave them out."""

from __future__ import annotations

import pytest

from glodrik_api import inventories
from glodrik_api import models as m
from test_inventory_sources import add_source, db, export, hosts_by_name, inv, sync  # noqa: F401  (fixtures)
from test_resources import api, ee_for, uid  # noqa: F401  (fixture)

VMS = export(
    {
        "vm1": {"status": "running", "power": {"state": "on"}},
        "vm2": {"status": "stopped", "power": {"state": "off"}},
        "vm3": {"other": 1},
    },
    {"vms": {"hosts": ["vm1", "vm2", "vm3"]}},
)


def _template(api, inv, **kw):
    return api.post(
        "/templates",
        {
            "name": f"tmpl-{uid()}",
            "project_id": inv["project"]["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee_for(api, inv["id"]),
            **kw,
        },
    )


def _spec(api, client, worker, template):
    job = api.post(f"/templates/{template['id']}/launch", {})
    r = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker)
    assert r.status_code == 200, r.text
    return r.json()["inventory"]


def test_switch_a_host_off_by_hand(api, inv, client, worker):
    i = inv["id"]
    web = api.post(f"/inventories/{i}/hosts", {"name": "web", "address": "192.0.2.1"})
    db_ = api.post(f"/inventories/{i}/hosts", {"name": "db", "address": "192.0.2.2", "enabled": False})
    api.post(f"/inventories/{i}/groups", {"name": "all_servers", "hosts": ["web", "db"]})
    assert web["enabled"] is True and db_["enabled"] is False and db_["disabled_by"] == []
    assert api.get(f"/inventories/{i}")["disabled_host_count"] == 1

    spec = _spec(api, client, worker, _template(api, inv))
    assert list(spec["hosts"]) == ["web"] and spec["groups"]["all_servers"]["hosts"] == ["web"]

    out = api.post(f"/inventories/{i}/hosts/enabled", {"ids": [web["id"], db_["id"]], "enabled": False}, expect=200)
    assert [h["enabled"] for h in out] == [False, False]
    api.patch(f"/inventories/{i}/hosts/{db_['id']}", {"enabled": True})
    assert api.get(f"/inventories/{i}")["disabled_host_count"] == 1
    api.patch(f"/inventories/{i}/hosts/{db_['id']}", {"enabled": None}, expect=422)
    api.post(f"/inventories/{i}/hosts/enabled", {"ids": [inv["project"]["id"]], "enabled": True}, expect=422)


def test_a_sourced_host_off_by_hand_stays_off(api, inv, db):
    src = add_source(api, inv, "vms")
    sync(db, src["id"], VMS)
    vm1 = hosts_by_name(api, inv)["vm1"]
    out = api.patch(f"/inventories/{inv['id']}/hosts/{vm1['id']}", {"enabled": False})
    assert out["enabled"] is False
    sync(db, src["id"], VMS)
    assert hosts_by_name(api, inv)["vm1"]["enabled"] is False


@pytest.mark.parametrize(
    ("var", "value", "off"),
    [
        ("status", "running", {"vm2"}),
        ("power.state", "on", {"vm2"}),
        ("status", "", {"vm1", "vm2"}),  # neither "running" nor "stopped" is a true value
        ("", "", set()),
    ],
)
def test_a_source_disables_hosts(api, inv, db, var, value, off):
    src = add_source(api, inv, "vms", enabled_var=var, enabled_value=value)
    sync(db, src["id"], VMS)
    hosts = hosts_by_name(api, inv)
    assert {n for n, h in hosts.items() if h["disabled_by"]} == off
    assert all(h["enabled"] for h in hosts.values())  # vm3 hasn't got the variable: no say


def test_true_values():
    src = m.InventorySource(enabled_var="up", enabled_value="")
    assert [inventories.enabled_claim(src, {"up": v}) for v in (True, "yes", "On", 1, 0, "no", None, [1])] == [
        True,
        True,
        True,
        True,
        False,
        False,
        False,
        False,
    ]
    assert inventories.enabled_claim(m.InventorySource(enabled_var="up", enabled_value="true"), {"up": True})
    assert inventories.enabled_claim(src, {"up": {"__ansible_unsafe": "yes"}}) is True
    assert inventories.enabled_claim(src, {}) is None


def test_changing_the_enabled_variable_applies_at_once(api, inv, db):
    src = add_source(api, inv, "vms")
    sync(db, src["id"], VMS)
    assert not any(h["disabled_by"] for h in hosts_by_name(api, inv).values())
    out = api.patch(
        f"/inventories/{inv['id']}/sources/{src['id']}", {"enabled_var": "status", "enabled_value": "running"}
    )
    assert (out["enabled_var"], out["enabled_value"]) == ("status", "running")
    vm2 = hosts_by_name(api, inv)["vm2"]
    assert [s["name"] for s in vm2["disabled_by"]] == ["vms"]
    assert api.get(f"/inventories/{inv['id']}")["disabled_host_count"] == 1
    # The source's sync says the same: nothing changed.
    again = sync(db, src["id"], VMS)
    assert again.hosts_changed == 0
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"enabled_var": ""})
    assert not hosts_by_name(api, inv)["vm2"]["disabled_by"]
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"enabled_var": "a b"}, expect=422)


def test_jobs_leave_out_hosts_a_source_disables(api, inv, db, client, worker):
    src = add_source(api, inv, "vms", enabled_var="status", enabled_value="running")
    sync(db, src["id"], VMS)
    spec = _spec(api, client, worker, _template(api, inv))
    assert sorted(spec["hosts"]) == ["vm1", "vm3"] and spec["groups"]["vms"]["hosts"] == ["vm1", "vm3"]


def test_delegating_to_a_disabled_host(api, inv, db):
    src = add_source(api, inv, "vms", enabled_var="status", enabled_value="running")
    sync(db, src["id"], VMS)
    # Saving is fine: it's a host of the inventory. Launching isn't while it's disabled.
    t = _template(api, inv, delegate_hosts=["vm2"])
    r = api.post(f"/templates/{t['id']}/launch", {}, expect=422)
    assert "delegate_hosts: disabled in the inventory: ['vm2']" in r["detail"]
    api.post(f"/templates/{_template(api, inv, delegate_hosts=['vm1'])['id']}/launch", {})


def test_copied_inventory_keeps_disabled_hosts(api, inv):
    i = inv["id"]
    api.post(f"/inventories/{i}/hosts", {"name": "off", "address": "192.0.2.3", "enabled": False})
    copy = api.post(f"/inventories/{i}/copy", {"name": f"copy-{uid()}"})
    assert api.get(f"/inventories/{copy['id']}")["disabled_host_count"] == 1
