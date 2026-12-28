# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The glodrik CLI against the system tests' API and worker: downloaded from
the API as glodrik.pyz, signed in with a personal API token, test runs of a working copy in the EE, with their
output in the terminal; a failed run's exit code; Ctrl-C cancels; no Tester role, no test run; the copy's
requirements files installed for the run.
No lab needed: the playbooks run against localhost."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import urllib.request
import uuid

import pytest

from conftest import EE
from test_projects import REQS_PLAYBOOK, git, publish_content  # noqa: F401 - git: a fixture

PLAYBOOK = """\
- name: From the working copy
  hosts: localhost
  gather_facts: false
  tasks:
    - name: Say hello
      ansible.builtin.debug:
        msg: "hello {{ who | default('world') }}"
    - name: A file of the working copy
      ansible.builtin.command: cat {{ playbook_dir }}/data.txt
"""


@pytest.fixture(scope="module")
def cli(api, tmp_path_factory):
    """glodrik.pyz from the API, signed in as the admin with a new personal API token."""
    d = tmp_path_factory.mktemp("cli")
    path = d / "glodrik"
    with urllib.request.urlopen(f"{api.url}/api/cli/glodrik.pyz", timeout=30) as r:
        path.write_bytes(r.read())
    path.chmod(0o755)
    token = api.call("POST", "/me/tokens", {"name": f"sys-{uuid.uuid4().hex[:6]}", "expires_days": 1})
    env = {**os.environ, "XDG_CONFIG_HOME": str(d / "config")}
    env.pop("GLODRIK_URL", None)
    env.pop("GLODRIK_TOKEN", None)
    r = subprocess.run(
        [sys.executable, str(path), "login", "--url", api.url, "--token-stdin"],
        input=token["token"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 0, r.stderr

    def run(*args, cwd=None, timeout=300, **kw):
        return subprocess.run(
            [sys.executable, str(path), *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, **kw
        )

    run.path, run.env, run.token = path, env, token
    yield run
    api.call("DELETE", f"/me/tokens/{token['id']}")


@pytest.fixture(scope="module")
def inventory(api):
    inv = api.call("POST", "/inventories", {"name": f"cli-{uuid.uuid4().hex[:6]}"})
    api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": "unused", "address": "192.0.2.1"})
    api.ee()  # the organization's execution environment with the EE's image: .glodrik.toml names it by its image
    return inv


@pytest.fixture
def working_copy(tmp_path, inventory):
    d = tmp_path / "wc"
    (d / "playbooks").mkdir(parents=True)
    (d / "playbooks/site.yml").write_text(PLAYBOOK)
    (d / "playbooks/data.txt").write_text("from-the-working-copy\n")
    (d / ".gitignore").write_text("secret.txt\n")
    (d / "secret.txt").write_text("never uploaded\n")
    (d / ".glodrik.toml").write_text(f'[run]\ninventory = "{inventory["name"]}"\nee = "{EE}"\n')
    git = ["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "x"], check=True)
    (d / "playbooks/data.txt").write_text("from-the-working-copy\n")  # unchanged; the run below changes it
    return d


def test_signed_in(cli, api):
    r = cli("whoami")
    assert r.returncode == 0 and r.stdout.startswith(f"{api.username} at {api.url}")


def test_a_test_run(cli, api, working_copy, inventory):
    (working_copy / "playbooks/data.txt").write_text("uncommitted-change\n")
    listed = cli("run", "playbooks/site.yml", "--list-files", cwd=working_copy)
    assert listed.stdout.split() == [".gitignore", ".glodrik.toml", "playbooks/data.txt", "playbooks/site.yml"]
    r = cli("run", "playbooks/site.yml", "-e", "who=cli", cwd=working_copy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert '"msg": "hello cli"' in r.stdout and "TASK [A file of the working copy]" in r.stdout
    assert "test run #" in r.stderr and "successful:" in r.stderr
    job_id = r.stderr.strip().rsplit("/jobs/", 1)[1]
    job = api.call("GET", f"/jobs/{job_id}")
    assert (job["trigger"], job["status"], job["inventory_id"], job["template_id"]) == (
        "cli",
        "successful",
        inventory["id"],
        None,
    )
    x = job["external"]
    assert x["cwd"] == str(working_copy) and x["git"]["dirty"] is True and x["upload"]["files"] == 4
    out = api.call("GET", f"/jobs/{job_id}/events")
    stdout = next(e for e in out if e["event"] == "runner_on_ok" and e["task"] == "A file of the working copy")
    assert stdout["data"]["event_data"]["res"]["stdout"] == "uncommitted-change"  # the working copy, not the commit


def test_a_role_repository(cli, api, working_copy):
    """The repository is the role; its tests find it through a link in tests/roles."""
    (working_copy / "tasks").mkdir()
    (working_copy / "tasks/main.yml").write_text("- ansible.builtin.debug:\n    msg: from-the-role\n")
    (working_copy / "tests/roles").mkdir(parents=True)
    (working_copy / "tests/roles/web").symlink_to("../..")
    (working_copy / "play.yml").write_text("- hosts: localhost\n  gather_facts: false\n  roles: [web]\n")
    r = cli("run", "play.yml", "--roles-path", "tests/roles", cwd=working_copy)
    assert r.returncode == 0 and "from-the-role" in r.stdout, r.stdout + r.stderr
    job = api.call("GET", f"/jobs/{r.stderr.strip().rsplit('/jobs/', 1)[1]}")
    assert job["external"]["roles_path"] == ["tests/roles"]


def test_hosts_that_cannot_be_reached(cli, api, working_copy):
    """Said at the top of the output; the playbook runs anyway."""
    n = uuid.uuid4().hex[:6]
    cred = api.call("POST", "/credentials", {"name": f"cli-{n}", "username": "deploy", "password": "not-shown-here"})
    inv = api.call("POST", "/inventories", {"name": f"cli-gone-{n}"})
    api.call(
        "POST",
        f"/inventories/{inv['id']}/hosts",
        {"name": "gone", "address": "127.0.0.1", "port": 2, "credential_id": cred["id"]},
    )
    api.call(
        "POST",
        f"/inventories/{inv['id']}/hosts",
        {"name": "here", "address": "127.0.0.1", "vars": {"ansible_connection": "local"}},
    )
    (working_copy / "all.yml").write_text(
        "- hosts: all\n  gather_facts: false\n  tasks:\n    - ansible.builtin.debug:\n        msg: still-runs\n"
    )
    r = cli("run", "all.yml", "-i", inv["name"], cwd=working_copy)
    assert r.returncode == 0, r.stdout + r.stderr
    before, _, after = r.stdout.partition("PLAY [all]")
    assert "Glodrik can't connect to 1 of 1 host:" in before
    assert f"gone (127.0.0.1:2, credential cli-{n}): " in before and "Connection refused" in before
    assert "here (" not in before and after.count("still-runs") == 2


def test_a_failed_run(cli, working_copy):
    (working_copy / "fail.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n"
        "    - ansible.builtin.fail:\n        msg: broken on purpose\n"
    )
    r = cli("run", "fail.yml", cwd=working_copy)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "broken on purpose" in r.stdout and "failed:" in r.stderr


def test_ctrl_c_cancels(cli, api, working_copy):
    (working_copy / "slow.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n"
        "    - name: Wait\n      ansible.builtin.command: sleep 120\n"
    )
    p = subprocess.Popen(
        [sys.executable, str(cli.path), "run", "slow.yml"],
        cwd=working_copy,
        env=cli.env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 120
    out = ""
    while "TASK [Wait]" not in out and time.monotonic() < deadline:
        out += p.stdout.readline()
    p.send_signal(signal.SIGINT)
    rest, err = p.communicate(timeout=180)
    assert p.returncode == 130, out + rest + err
    assert "canceling the run" in err and "canceled:" in err
    job = api.call("GET", f"/jobs/{err.strip().rsplit('/jobs/', 1)[1]}")
    assert job["status"] == "canceled"


def test_no_tester_role(cli, api, working_copy, tmp_path):
    user = api.call("POST", "/users", {"username": f"dev-{uuid.uuid4().hex[:6]}", "password": "a password for dev!"})
    api.call(
        "POST", "/grants", {"user_id": user["id"], "role": "editor", "scope_type": "team", "scope_id": api.team["id"]}
    )
    from conftest import sign_in

    session = sign_in(api.url, user["username"], "a password for dev!")
    req = urllib.request.Request(
        f"{api.url}/api/me/tokens",
        method="POST",
        data=b'{"name": "dev"}',
        headers={"Authorization": f"Bearer {session}", "Content-Type": "application/json"},
    )
    import json

    with urllib.request.urlopen(req) as r:
        token = json.loads(r.read())["token"]
    env = {**cli.env, "GLODRIK_URL": api.url, "GLODRIK_TOKEN": token}
    r = subprocess.run(
        [sys.executable, str(cli.path), "run", "playbooks/site.yml"],
        cwd=working_copy,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 1 and "Tester role" in r.stderr, r.stderr
    api.call("DELETE", f"/users/{user['id']}")


def test_requirements_files(cli, api, working_copy, git, tmp_path):  # noqa: F811 - git: the fixture
    """The copy's collections/requirements.yml and roles/requirements.yml are installed for the run, unless
    --no-requirements; the copy on the developer's machine stays as it is."""
    files_url = git.http_url.replace("/demo.git", "/files")
    publish_content(git, tmp_path / "content", "collection-from-requirements")
    (working_copy / "reqs.yml").write_text(REQS_PLAYBOOK)
    (working_copy / "collections").mkdir()
    (working_copy / "collections/requirements.yml").write_text(
        f"collections:\n  - name: {files_url}/test-demo-latest.tar.gz\n    type: url\n"
    )
    (working_copy / "roles").mkdir()
    (working_copy / "roles/requirements.yml").write_text(f"- src: {files_url}/myrole.tar.gz\n  name: myrole\n")
    r = cli("run", "reqs.yml", cwd=working_copy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "collection-from-requirements" in r.stdout and "role-ok" in r.stdout
    assert not (working_copy / ".glodrik").exists()
    job = api.call("GET", f"/jobs/{r.stderr.strip().rsplit('/jobs/', 1)[1]}")
    assert job["external"]["install_requirements"] is True

    r = cli("run", "reqs.yml", "--no-requirements", cwd=working_copy)
    assert r.returncode == 1, r.stdout + r.stderr  # the role isn't there: listing the play's hosts fails
    assert "The role 'test.demo.show' was not found" in r.stderr

    # A requirement that can't be installed fails the run before it starts, saying why.
    (working_copy / "roles/requirements.yml").write_text(f"- src: {files_url}/missing.tar.gz\n  name: missing\n")
    r = cli("run", "reqs.yml", cwd=working_copy)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "installing roles/requirements.yml failed" in r.stderr
