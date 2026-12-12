# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""External runs (docs: design/external-runs.md): a real ansible-playbook with the glodrik.report collection,
installed from the system tests' API, reports to it. With the tests' own ansible-core (requirements.txt), and with
an older one (older-ansible/: the callback API changed in 2.19). Also: Glodrik unreachable (the
playbook goes on) and an interrupted run.
No lab needed: the playbooks run against localhost."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
import uuid

import pytest

from conftest import EE, HERE

pytestmark = pytest.mark.skipif(shutil.which("ansible-playbook") is None, reason="no ansible-playbook on this host")

PLAYBOOK = """\
- name: External run
  hosts: localhost
  gather_facts: true
  tasks:
    - name: Say hello
      ansible.builtin.debug:
        msg: "hello from {{ ansible_hostname }}"
    - name: A secret
      ansible.builtin.command: echo the-secret-value
      no_log: true
      changed_when: false
    - name: A loop
      ansible.builtin.command: "echo {{ item }}"
      loop: [first, second]
    - name: Skipped
      ansible.builtin.debug:
        msg: never
      when: false
    - name: Fails but ignored
      ansible.builtin.command: /bin/false
      ignore_errors: true
    - name: Fails
      ansible.builtin.fail:
        msg: this one fails
"""


@pytest.fixture(scope="module")
def token(api):
    t = api.call("POST", "/report-tokens", {"team_id": api.team["id"], "name": f"sys-{uuid.uuid4().hex[:6]}"})
    yield t
    api.call("DELETE", f"/report-tokens/{t['id']}")


@pytest.fixture(scope="module")
def collections(api, tmp_path_factory):
    """The collection, installed as a controller would: from the API's URL."""
    path = tmp_path_factory.mktemp("collections")
    subprocess.run(
        ["ansible-galaxy", "collection", "install", f"{api.url}/api/external/collection", "-p", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert (path / "ansible_collections/glodrik/report/plugins/callback/report.py").exists()
    return path


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    """A git repository with the playbook, a remote with a login in its URL, and an uncommitted change."""
    d = tmp_path_factory.mktemp("repo")
    (d / "site.yml").write_text(PLAYBOOK)
    (d / "README").write_text("x\n")
    git = ["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "playbook"], check=True)
    subprocess.run(
        [*git, "remote", "add", "origin", "https://ops:not-for-glodrik@git.example.com/ops/site.git"], check=True
    )
    (d / "README").write_text("changed\n")
    commit = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    return d, commit


def env(api, token, collections, **extra) -> dict:
    return {
        **os.environ,
        "GLODRIK_REPORT_URL": api.url,
        "GLODRIK_REPORT_TOKEN": token["token"],
        "ANSIBLE_COLLECTIONS_PATH": str(collections),
        "ANSIBLE_CALLBACKS_ENABLED": "glodrik.report.report",
        "ANSIBLE_LOCALHOST_WARNING": "false",
        "ANSIBLE_INVENTORY_UNPARSED_WARNING": "false",
        **extra,
    }


def runs_of(api, token) -> list[dict]:
    return [
        j
        for j in api.call("GET", "/jobs")
        if j["kind"] == "external" and (j["external"] or {}).get("token") == token["name"]
    ]


def events(api, job_id, count) -> list[dict]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        evs = api.call("GET", f"/jobs/{job_id}/events")
        if len(evs) >= count:
            return evs
        time.sleep(0.3)
    raise AssertionError(f"{len(evs)} of {count} events stored")


def check_run(api, job, commit=None):
    """What every reported run of PLAYBOOK has: its result, output, censored secret and no facts."""
    assert job["status"] == "failed" and job["rc"] == 2 and job["kind"] == "external"
    evs = events(api, job["id"], job["event_count"])
    assert job["event_count"] == len(evs) and [e["counter"] for e in evs] == list(range(1, len(evs) + 1))
    text = "\n".join(e["stdout"] for e in evs)
    for line in (
        "PLAY [External run]",
        "TASK [Say hello]",
        '"msg": "hello from',
        "changed: [localhost] => (item=first)",
        "skipping: [localhost]",
        "...ignoring",
        "fatal: [localhost]: FAILED!",
        "this one fails",
        "PLAY RECAP",
    ):
        assert line in text, line
    raw = json.dumps(evs)
    assert "the-secret-value" not in raw and "has been hidden due to the fact that 'no_log: true'" in raw
    assert "ansible_facts" not in raw and '"invocation"' not in raw
    hosts = api.call("GET", f"/jobs/{job['id']}/hosts")
    assert [h["host"] for h in hosts] == ["localhost"] and hosts[0]["failed"] == 1 and hosts[0]["ignored"] == 1
    if commit:
        git = job["external"]["git"]
        assert git["commit"] == commit and git["branch"] == "main" and git["dirty"] is True
        assert git["remote"] == "https://git.example.com/ops/site.git"  # no login


def test_a_reported_run(api, token, collections, repo):
    d, commit = repo
    before = {j["id"] for j in runs_of(api, token)}
    r = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", "-c", "local", "--diff", "site.yml"],
        cwd=d,
        env=env(api, token, collections),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 2, r.stdout + r.stderr
    assert "Glodrik: reported as external run #" in r.stdout, r.stdout + r.stderr
    job = next(j for j in runs_of(api, token) if j["id"] not in before)
    check_run(api, job, commit)
    x = job["external"]
    assert (
        job["playbook"] == "site.yml"
        and x["cwd"] == str(d)
        and x["diff"] is True
        and x["inventories"] == ["localhost,"]
    )
    # The version the API served: the pinned release, or the checkout next to this repository in development.
    served = json.loads((collections / "ansible_collections/glodrik/report/MANIFEST.json").read_text())
    assert x["ansible_version"] and x["plugin_version"] == served["collection_info"]["version"]
    assert f"/jobs/{job['id']}" in r.stdout or f"#{job['number']}" in r.stdout


OLDER_ANSIBLE = "localhost/glodrik-test-older-ansible"


def test_an_older_ansible(api, token, collections, repo):
    """ansible-core before 2.19 hands callbacks another result object (older-ansible/: 2.18)."""
    subprocess.run(
        ["podman", "build", "-q", "-t", OLDER_ANSIBLE, str(HERE / "older-ansible")], check=True, capture_output=True
    )
    d, commit = repo
    before = {j["id"] for j in runs_of(api, token)}
    r = subprocess.run(
        [
            "podman",
            "run",
            "--rm",
            "--network",
            "host",
            "--user",
            "0",
            "-e",
            "HOME=/tmp",
            "-v",
            f"{d}:/work:Z",
            "-v",
            f"{collections}:/collections:ro,Z",
            "-w",
            "/work",
            "-e",
            f"GLODRIK_REPORT_URL={api.url}",
            "-e",
            f"GLODRIK_REPORT_TOKEN={token['token']}",
            "-e",
            "ANSIBLE_COLLECTIONS_PATH=/collections",
            "-e",
            "ANSIBLE_CALLBACKS_ENABLED=glodrik.report.report",
            "-e",
            "GIT_CONFIG_COUNT=1",
            "-e",
            "GIT_CONFIG_KEY_0=safe.directory",
            "-e",
            "GIT_CONFIG_VALUE_0=*",
            OLDER_ANSIBLE,
            "ansible-playbook",
            "-i",
            "localhost,",
            "-c",
            "local",
            "site.yml",
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 2, r.stdout + r.stderr
    assert "Glodrik: reported as external run #" in r.stdout, r.stdout + r.stderr
    job = next(j for j in runs_of(api, token) if j["id"] not in before)
    check_run(api, job)
    assert job["external"]["ansible_version"].startswith("2.18.")  # really an older one


def test_glodrik_unreachable(token, collections, repo, tmp_path):
    """The playbook runs as it would without the plugin, and says at its end that it wasn't reported."""
    (tmp_path / "ok.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n    - ansible.builtin.debug:\n        msg: hi\n"
    )
    started = time.monotonic()
    r = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", "-c", "local", "ok.yml"],
        cwd=tmp_path,
        env={
            **os.environ,
            "GLODRIK_REPORT_URL": "http://127.0.0.1:9",
            "GLODRIK_REPORT_TOKEN": token["token"],
            "ANSIBLE_COLLECTIONS_PATH": str(collections),
            "ANSIBLE_CALLBACKS_ENABLED": "glodrik.report.report",
            "GLODRIK_REPORT_FLUSH_TIMEOUT": "5",
        },
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ok=1" in r.stdout and "wasn't fully reported to Glodrik" in r.stdout + r.stderr
    assert time.monotonic() - started < 45


def test_a_wrong_token(api, collections, tmp_path):
    (tmp_path / "ok.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n    - ansible.builtin.debug:\n        msg: hi\n"
    )
    r = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", "-c", "local", "ok.yml"],
        cwd=tmp_path,
        env=env(api, {"token": "glodrik_rt_wrong"}, collections),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0 and "Glodrik answered 401: invalid reporting token" in r.stdout + r.stderr


def test_an_interrupted_run(api, token, collections, tmp_path):
    """Ctrl-C: no play recap, so the run ends as an error at once instead of waiting to be found quiet."""
    (tmp_path / "slow.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n"
        "    - name: Wait\n      ansible.builtin.command: sleep 60\n"
    )
    before = {j["id"] for j in runs_of(api, token)}
    p = subprocess.Popen(
        ["ansible-playbook", "-i", "localhost,", "-c", "local", "slow.yml"],
        cwd=tmp_path,
        env=env(api, token, collections),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    deadline = time.monotonic() + 60
    while not [j for j in runs_of(api, token) if j["id"] not in before] and time.monotonic() < deadline:
        time.sleep(0.5)
    time.sleep(2)  # into the task
    os.killpg(p.pid, signal.SIGINT)
    out, _ = p.communicate(timeout=60)
    job = next(j for j in runs_of(api, token) if j["id"] not in before)
    deadline = time.monotonic() + 30
    while job["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.5)
        job = api.call("GET", f"/jobs/{job['id']}")
    assert job["status"] == "error" and "without its play recap" in job["error"], out


@pytest.mark.parametrize("enabled", ["glodrik.report.report", "ansible.builtin.tree, glodrik.report.report"])
def test_ignored_in_glodriks_own_jobs(api, token, collections, tmp_path, enabled):
    """A project whose ansible.cfg enables the plugin (for its users' runs elsewhere), with the collection
    in the project so it would load: a Glodrik job of it runs as always, reports nothing and doesn't warn."""
    project = tmp_path / "project"
    project.mkdir()
    shutil.copytree(collections, project / "collections")
    (project / "ansible.cfg").write_text(
        f"[defaults]\ncallbacks_enabled = {enabled}\ncollections_path = ./collections\n\n"
        f"[callback_glodrik_report]\nurl = {api.url}\n\n[callback_tree]\ndirectory = /tmp/glodrik-tree\n"
    )
    (project / "hello.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n"
        "    - name: Say hello\n      ansible.builtin.debug:\n        msg: hi\n"
    )
    n = uuid.uuid4().hex[:6]
    inv = api.call("POST", "/inventories", {"name": f"cfg-{n}"})
    proj = api.call("POST", "/projects", {"name": f"cfg-{n}", "path": str(project)})
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"cfg-{n}",
            "project_id": proj["id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    before = {j["id"] for j in api.call("GET", "/jobs") if j["kind"] == "external"}
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert job["status"] == "successful", job
    text = "\n".join(e["stdout"] for e in api.call("GET", f"/jobs/{job['id']}/events"))
    assert '"msg": "hi"' in text
    # Nothing about the plugin; Ansible's own notice that the tree callback is deprecated (2.22) aside.
    own = "\n".join(line for line in text.splitlines() if "tree" not in line)
    assert "glodrik.report" not in own and "GLODRIK_REPORT" not in own and "callback" not in own.lower(), text
    assert {j["id"] for j in api.call("GET", "/jobs") if j["kind"] == "external"} == before


def test_quiet_with_glodrik_job_set(api, token, collections, tmp_path):
    """Should the worker's filter miss a way of enabling it, the plugin itself stays quiet inside a job."""
    (tmp_path / "ok.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n    - ansible.builtin.debug:\n        msg: hi\n"
    )
    before = {j["id"] for j in runs_of(api, token)}
    r = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", "-c", "local", "ok.yml"],
        cwd=tmp_path,
        env=env(api, token, collections, GLODRIK_JOB="1"),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0 and "Glodrik" not in r.stdout + r.stderr and "glodrik.report" not in r.stdout + r.stderr
    assert {j["id"] for j in runs_of(api, token)} == before
