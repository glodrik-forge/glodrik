# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Execution environments with the real worker and podman (docs: design/execution-environments.md): the worker
inspects an image (versions, collections, tools) and reports the images it has; "always" pulls before every job;
"never" with an image the worker lacks fails the inspection and the job, saying why. No lab needed."""

from __future__ import annotations

import time
import uuid

import pytest

from conftest import EE, HERE, PULL_EE


def wait_inspected(api, ee_id, timeout=180) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ee = api.call("GET", f"/execution-environments/{ee_id}")
        if ee["inspection_status"] in ("ok", "failed"):
            return ee
        time.sleep(2)
    raise AssertionError(f"not inspected: {ee}; worker log:\n{(api.logs / 'worker.log').read_text()[-3000:]}")


def make(api, image, **kw) -> dict:
    return api.call("POST", "/execution-environments", {"name": f"ee-{uuid.uuid4().hex[:6]}", "image": image, **kw})


def test_inspection(api):
    ee = wait_inspected(api, make(api, EE)["id"])
    assert ee["inspection_status"] == "ok", ee["inspection_error"]
    ins = ee["inspection"]
    assert ins["ansible_core"].startswith("2.") and ins["python"] and ins["ansible_runner"]
    assert ins["digest"].startswith("sha256:") and ins["os"]
    assert ins["tools"]["ssh"] and ins["tools"]["ansible-runner"] and "setsid" in ins["tools"]  # the broker's, reported
    assert ee["missing"] == []
    names = {c["name"] for c in ins["collections"]}
    assert names and not any(n.startswith("ansible._") for n in names)
    # The worker reports the image with its heartbeat (every 15 s).
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        workers = api.call("GET", f"/execution-environments/{ee['id']}/workers")
        if any(w["has_image"] and w["digest"] == ins["digest"] for w in workers):
            break
        time.sleep(2)
    else:
        raise AssertionError(f"no worker reports {EE}: {workers}")


def test_never_pulled_and_missing(api):
    ee = wait_inspected(api, make(api, "localhost/glodrik-not-there:1", pull="never")["id"])
    assert ee["inspection_status"] == "failed" and "never pulled" in ee["inspection_error"]
    inv = api.call("POST", "/inventories", {"name": f"ee-{uuid.uuid4().hex[:6]}"})
    proj = api.call("POST", "/projects", {"name": f"ee-{uuid.uuid4().hex[:6]}", "path": str(HERE / "project")})
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"never-{uuid.uuid4().hex[:6]}",
            "project_id": proj["id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee["id"],
        },
    )
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert job["status"] == "error" and "never pulled" in job["error"], job["error"]


@pytest.mark.skipif(not PULL_EE, reason="GLODRIK_PULL_EE names no image in a registry to pull")
def test_always_pulled(api):
    ee = make(api, PULL_EE, pull="always")
    ee = wait_inspected(api, ee["id"])
    assert ee["inspection_status"] == "ok", ee["inspection_error"]
