# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library with the real ansible-galaxy (docs: design/library.md): publishing to a namespace, the import job in
the management EE without network, installing, a tarball whose files don't match its manifest, a version that
can't come in twice with other content, and roles installed with ansible-galaxy role install.

ansible-galaxy runs on this machine against the backend's address; the import job's EE gets the tarball from the
worker, so it needs no network. Syncs from remote sources need a Galaxy server the EE can reach and aren't covered
here (the API's and the worker's tests cover their parts).
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import tarfile
import time
import urllib.request
import uuid
from pathlib import Path

import pytest

MODULE = '''#!/usr/bin/python
DOCUMENTATION = r"""
module: hello
short_description: Says hello
description: Says hello to C(name).
options:
  name:
    description: Whom to greet.
    type: str
    required: true
"""
EXAMPLES = r"""
- sys_lib.tools.hello:
    name: world
"""
RETURN = r"""
msg:
  description: The greeting.
  type: str
  returned: always
"""
from ansible.module_utils.basic import AnsibleModule


def main():
    m = AnsibleModule(argument_spec=dict(name=dict(type="str", required=True)))
    m.exit_json(changed=False, msg="hello " + m.params["name"])


if __name__ == "__main__":
    main()
'''


def build(src: Path, out: Path, namespace: str, version: str, description: str) -> Path:
    (src / "plugins" / "modules").mkdir(parents=True, exist_ok=True)
    (src / "meta").mkdir(exist_ok=True)
    (src / "galaxy.yml").write_text(
        f"namespace: {namespace}\nname: tools\nversion: {version}\nreadme: README.md\nauthors: [Glodrik tests]\n"
        f"description: {description}\nlicense: [GPL-3.0-or-later]\ntags: [testing]\n"
    )
    (src / "README.md").write_text("# Tools\n\nFor **tests**.\n")
    (src / "meta" / "runtime.yml").write_text("requires_ansible: '>=2.15.0'\n")
    (src / "plugins" / "modules" / "hello.py").write_text(MODULE)
    out.mkdir(exist_ok=True)
    subprocess.run(
        ["ansible-galaxy", "collection", "build", str(src), "--output-path", str(out), "--force"],
        check=True,
        capture_output=True,
    )
    return out / f"{namespace}-tools-{version}.tar.gz"


@pytest.fixture(scope="module")
def library(api, tmp_path_factory):
    """A namespace of the team "Default", a personal API token and ansible-galaxy's settings for the Library."""
    name = f"sys_{uuid.uuid4().hex[:6]}"
    ns = api.call("POST", "/namespaces", {"name": name, "team_id": api.team["id"]})
    token = api.call("POST", "/me/tokens", {"name": f"sys-{uuid.uuid4().hex[:6]}", "expires_days": 1})
    d = tmp_path_factory.mktemp("galaxy")
    cfg = d / "ansible.cfg"
    cfg.write_text(
        f"[galaxy]\nserver_list = glodrik\n\n[galaxy_server.glodrik]\nurl = {api.url}/api/library/Default/\n"
    )
    env = {
        "ANSIBLE_CONFIG": str(cfg),
        "ANSIBLE_GALAXY_SERVER_GLODRIK_TOKEN": token["token"],
        "PATH": os.environ["PATH"],
    }
    yield {"ns": ns, "env": env, "dir": d}
    api.call("DELETE", f"/me/tokens/{token['id']}")


def galaxy(library, *args, check=True):
    r = subprocess.run(
        ["ansible-galaxy", "collection", *args], env=library["env"], capture_output=True, text=True, timeout=300
    )
    if check:
        assert r.returncode == 0, r.stdout + r.stderr
    return r


def test_publish_import_install(api, library, tmp_path):
    ns = library["ns"]
    tarball = build(tmp_path / "src", tmp_path / "out", ns["name"], "1.0.0", "Tools for tests")
    # publish waits for the import job: it ran in the management EE.
    r = galaxy(library, "publish", str(tarball))
    assert "successfully published and imported" in r.stdout
    c = next(x for x in api.call("GET", f"/collections?namespace={ns['id']}") if x["name"] == "tools")
    assert (c["latest_version"], c["description"], c["tags"]) == ("1.0.0", "Tools for tests", ["testing"])
    v = api.call("GET", f"/collections/{c['id']}")["versions"][0]
    assert (v["state"], v["source"], v["requires_ansible"]) == ("ok", "publish", ">=2.15.0")
    detail = api.call("GET", f"/collection-versions/{v['id']}")
    assert detail["contents"] == [{"content_type": "module", "name": "hello", "description": "Says hello"}]
    assert detail["readme"].startswith("# Tools")
    docs = api.call("GET", f"/collection-versions/{v['id']}/docs/module/hello")
    assert docs["doc"]["options"]["name"]["required"] is True
    job = api.call("GET", f"/jobs/{v['import_job_id']}")
    assert (job["kind"], job["status"]) == ("library_import", "successful")
    assert "MANIFEST.json matches" in api.stream(f"/jobs/{job['id']}/events/stream")

    # Installed with ansible-galaxy, the module runs.
    inst = tmp_path / "inst"
    galaxy(library, "install", f"{ns['name']}.tools:1.0.0", "-p", str(inst))
    out = subprocess.run(
        ["ansible", "localhost", "-m", f"{ns['name']}.tools.hello", "-a", "name=library"],
        env={**library["env"], "ANSIBLE_COLLECTIONS_PATH": str(inst)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert "hello library" in out.stdout, out.stdout + out.stderr

    # The same version with other content is refused; the same file again is fine.
    other = build(tmp_path / "src2", tmp_path / "out2", ns["name"], "1.0.0", "Changed")
    r = galaxy(library, "publish", str(other), check=False)
    assert r.returncode != 0 and "Version already exists" in r.stdout + r.stderr
    galaxy(library, "publish", str(tarball))


def test_tampered_tarball_fails_its_import(api, library, tmp_path):
    """A file changed after the build: the import job fails with the reason, the version can't be installed."""
    ns = library["ns"]
    tarball = build(tmp_path / "src", tmp_path / "out", ns["name"], "2.0.0", "Tools for tests")
    unpacked = tmp_path / "unpacked"
    with tarfile.open(tarball) as t:
        t.extractall(unpacked, filter="data")
    (unpacked / "README.md").write_text("changed\n")
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(bad, "w:gz") as t:
        for p in sorted(unpacked.rglob("*")):
            t.add(p, arcname=str(p.relative_to(unpacked)), recursive=False)
    r = galaxy(library, "publish", str(bad), check=False)
    assert r.returncode != 0
    c = next(x for x in api.call("GET", f"/collections?namespace={ns['id']}") if x["name"] == "tools")
    v = next(x for x in api.call("GET", f"/collections/{c['id']}")["versions"] if x["version"] == "2.0.0")
    deadline = time.monotonic() + 120
    while v["state"] == "importing" and time.monotonic() < deadline:
        time.sleep(1)
        v = api.call("GET", f"/collection-versions/{v['id']}")
    assert (v["state"], v["import_error"]) == ("failed", "Manifest doesn't match the files: README.md was changed")
    assert api.call("GET", f"/jobs/{v['import_job_id']}")["status"] == "failed"
    versions = json.loads(
        subprocess.run(
            [
                "curl",
                "-sf",
                "-H",
                f"Authorization: Token {library['env']['ANSIBLE_GALAXY_SERVER_GLODRIK_TOKEN']}",
                f"{api.url}/api/library/Default/v3/collections/{ns['name']}/tools/versions/",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    assert [x["version"] for x in versions["data"]] == ["1.0.0"]  # the failed one isn't offered


def role_tarball(path: Path, top: str, tasks: str, meta: str) -> bytes:
    """A role as GitHub's tarballs have it: one top directory with meta/main.yml and tasks/main.yml."""
    with tarfile.open(path, "w:gz") as t:
        for name, text in (("meta/main.yml", meta), ("tasks/main.yml", tasks), ("README.md", "# A role\n")):
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return path.read_bytes()


def upload_role(api, ns_id: str, name: str, version: str, data: bytes) -> dict:
    req = urllib.request.Request(
        f"{api.url}/api/namespaces/{ns_id}/roles?name={name}&version={version}",
        method="POST",
        data=data,
        headers={"Authorization": f"Bearer {api.token}", "Content-Type": "application/gzip"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def test_role_upload_install(api, library, tmp_path):
    """Two roles uploaded in the UI's way, one needing the other: ansible-galaxy role install gets both through the
    v1 API and the signed downloads, and a play runs them."""
    ns = library["ns"]["name"]
    base = role_tarball(
        tmp_path / "base.tar.gz",
        "ansible-role-base-1.0.0",
        "- ansible.builtin.debug:\n    msg: base role ran\n",
        "galaxy_info:\n  author: Glodrik tests\n  description: The base\n  license: MIT\n"
        "  min_ansible_version: '2.15'\n  galaxy_tags: [testing]\ndependencies: []\n",
    )
    app = role_tarball(
        tmp_path / "app.tar.gz",
        "app",
        "- ansible.builtin.debug:\n    msg: app role ran\n",
        f"galaxy_info:\n  author: Glodrik tests\n  description: The app\n  license: MIT\n"
        f"dependencies:\n  - role: {ns}.base\n",
    )
    versions = [
        upload_role(api, library["ns"]["id"], "base", "1.0.0", base),
        upload_role(api, library["ns"]["id"], "app", "v2.1", app),
    ]
    for v in versions:
        deadline = time.monotonic() + 180
        while v["state"] == "importing" and time.monotonic() < deadline:
            time.sleep(1)
            v = api.call("GET", f"/collection-versions/{v['id']}")
        assert v["state"] == "ok", v
    detail = api.call("GET", f"/collection-versions/{versions[1]['id']}")
    dep = detail["dependencies"][0]
    assert (dep["name"], dep["version"], dep["collection_id"], dep["satisfied"]) == (
        f"{ns}.base",
        "*",
        versions[0]["collection_id"],
        True,
    )
    assert detail["readme"].startswith("# A role")
    roles = {c["name"]: c for c in api.call("GET", f"/collections?namespace={library['ns']['id']}&kind=role")}
    assert (roles["base"]["description"], roles["base"]["tags"]) == ("The base", ["testing"])

    inst = tmp_path / "roles"
    r = subprocess.run(
        ["ansible-galaxy", "role", "install", f"{ns}.app", "-p", str(inst)],
        env=library["env"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"{ns}.app (v2.1) was installed successfully" in r.stdout, r.stdout
    assert f"{ns}.base (1.0.0) was installed successfully" in r.stdout, r.stdout
    play = tmp_path / "play.yml"
    play.write_text(f"- hosts: localhost\n  gather_facts: false\n  roles: [{ns}.app]\n")
    out = subprocess.run(
        ["ansible-playbook", str(play)],
        env={**library["env"], "ANSIBLE_ROLES_PATH": str(inst)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.index("base role ran") < out.stdout.index("app role ran")
