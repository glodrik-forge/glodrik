# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automation content of a synced commit (catalog.py): playbooks with their first play's name, roles and
collections from the repository and from the requirements files."""

from __future__ import annotations

import json
from pathlib import Path

from glodrik_worker import catalog


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_scan(tmp_path):
    repo, inst = tmp_path / "repo", tmp_path / "install"
    write(repo / "site.yml", "- name: Apply the complete Linux baseline\n  hosts: all\n- hosts: db\n")
    write(repo / "all.yml", "- import_playbook: site.yml\n- ansible.builtin.import_playbook: other.yml\n")
    write(repo / "playbooks" / "patch.yml", "- hosts: all\n  tasks: []\n")  # no name
    write(repo / "vars.yml", "a: 1\n")  # not a playbook
    write(repo / "roles" / "baseline" / "tasks" / "main.yml", "- debug: {}\n")
    write(
        repo / "roles" / "baseline" / "meta" / "main.yml",
        "galaxy_info:\n  description: |\n    Linux   baseline\n    for RHEL\n  author: ops\n  license: MIT\n"
        "  min_ansible_version: '2.15'\n  platforms:\n    - name: EL\n      versions: ['9']\n  galaxy_tags: []\n"
        "dependencies:\n  - common\n  - role: ssh\n    vars: {port: 22}\n",
    )
    write(repo / "roles" / "README.md", "not a role\n")
    (repo / "roles" / "empty").mkdir()  # no role directories: not a role
    write(repo / "playbooks" / "roles" / "local" / "handlers" / "main.yml", "[]\n")
    write(
        repo / "collections" / "ansible_collections" / "acme" / "tools" / "galaxy.yml",
        "namespace: acme\nname: tools\nversion: 0.3.0\ndescription: Vendored tools\nauthors: [ops]\n"
        "dependencies: {ansible.posix: '>=1.5'}\nbuild_ignore: [tests]\nrepository: https://example.org/tools\n",
    )
    write(
        repo / "collections" / "ansible_collections" / "acme" / "tools" / "roles" / "inner" / "tasks" / "main.yml",
        "[]\n",
    )
    write(repo / ".hidden" / "roles" / "secret" / "tasks" / "main.yml", "[]\n")
    write(
        inst / ".glodrik" / "collections" / "ansible_collections" / "ansible" / "posix" / "MANIFEST.json",
        json.dumps(
            {
                "collection_info": {
                    "namespace": "ansible",
                    "name": "posix",
                    "version": "1.6.2",
                    "description": "POSIX " + "x" * 400,
                }
            }
        ),
    )
    write(inst / ".glodrik" / "roles" / "myrole" / "tasks" / "main.yml", "[]\n")
    write(inst / ".glodrik" / "roles" / "myrole" / "meta" / ".galaxy_install_info", "version: v2.1\n")

    got = catalog.scan(repo, inst)
    names = {p["path"]: p["name"] for p in got["playbooks"]}
    assert names == {
        "all.yml": "imports site.yml, other.yml",
        "site.yml": "Apply the complete Linux baseline",
        "playbooks/patch.yml": None,
    }
    roles = {r["name"]: r for r in got["roles"]}
    assert set(roles) == {"baseline", "local", "myrole", "acme.tools.inner"}  # not hidden
    # A collection's roles by their full name, with the collection's version.
    assert {k: roles["acme.tools.inner"][k] for k in ("path", "source", "version", "collection")} == {
        "path": "collections/ansible_collections/acme/tools/roles/inner",
        "source": "repository",
        "version": "0.3.0",
        "collection": "acme.tools",
    }
    assert roles["baseline"] == {
        "name": "baseline",
        "path": "roles/baseline",
        "source": "repository",
        "version": None,
        "description": "Linux baseline for RHEL",
        "meta": {
            "author": "ops",
            "license": "MIT",
            "min_ansible_version": "2.15",
            "platforms": [{"name": "EL", "versions": ["9"]}],
            "dependencies": ["common", {"role": "ssh"}],
        },
    }
    assert roles["local"]["path"] == "playbooks/roles/local"
    assert (roles["myrole"]["source"], roles["myrole"]["version"]) == ("requirements", "v2.1")
    colls = {c["name"]: c for c in got["collections"]}
    assert (colls["acme.tools"]["source"], colls["acme.tools"]["version"]) == ("repository", "0.3.0")
    assert (colls["ansible.posix"]["source"], colls["ansible.posix"]["version"]) == ("requirements", "1.6.2")
    assert len(colls["ansible.posix"]["description"]) == catalog.MAX_TEXT
    assert colls["acme.tools"]["meta"] == {
        "authors": ["ops"],
        "dependencies": {"ansible.posix": ">=1.5"},
        "repository": "https://example.org/tools",
    }
    assert colls["ansible.posix"]["meta"] is None and roles["local"]["meta"] is None


def test_links_and_broken_files_are_ignored(tmp_path):
    repo, outside = tmp_path / "repo", tmp_path / "outside"
    write(outside / "roles" / "evil" / "tasks" / "main.yml", "[]\n")
    write(outside / "play.yml", "- name: Outside\n  hosts: all\n")
    repo.mkdir()
    (repo / "roles").symlink_to(outside / "roles")
    (repo / "linked.yml").symlink_to(outside / "play.yml")
    write(repo / "broken.yml", "- name: [unclosed\n")
    write(repo / "roles2" / "roles" / "x" / "meta" / "main.yml", "galaxy_info: [not, a, mapping]\n")
    got = catalog.scan(repo)
    assert got["playbooks"] == [] and [r["name"] for r in got["roles"]] == ["x"]
    assert got["roles"][0]["description"] is None and got["collections"] == []


def test_play_options(tmp_path):
    """Every play's options in the file's order, without tasks, handlers and variables; roles by name and how
    they're applied; values bounded and plain JSON."""
    repo = tmp_path / "repo"
    write(
        repo / "site.yml",
        """\
- name: Web servers
  hosts: web
  become: true
  gather_facts: false
  serial: [1, "30%"]
  tags: [web]
  vars: {secret: s3cr3t}
  vars_prompt: [{name: pw, prompt: "Password?"}]
  vars_files: [vars/web.yml]
  roles:
    - common
    - role: nginx
      vars: {port: 8080}
      listen: 8080
      tags: [nginx]
  pre_tasks: [{debug: {}}]
  tasks: [{debug: {}}]
  post_tasks: [{debug: {}}]
  handlers: [{name: restart, service: {}}]
  environment: {PATH: /usr/bin}
  timeout: .nan
  when: ansible_date == 2024-01-02
- import_playbook: other.yml
""",
    )
    plays = catalog.scan(repo)["playbooks"][0]
    assert plays["plays_more"] == 0
    first, second = plays["plays"]
    assert list(first) == [
        "name",
        "hosts",
        "become",
        "gather_facts",
        "serial",
        "tags",
        "vars_files",
        "roles",
        "environment",
        "timeout",
        "when",
    ]
    assert first["roles"] == ["common", {"role": "nginx", "tags": ["nginx"]}]
    assert first["timeout"] == "nan"
    assert json.dumps(plays)  # plain JSON
    assert second == {"import_playbook": "other.yml"}


def test_play_options_are_bounded(tmp_path):
    repo = tmp_path / "repo"
    play = (
        "- name: Play\n  hosts: all\n  module_defaults: {big: '"
        + "x" * 2000
        + "'}\n  tags: ["
        + ", ".join(f"t{i}" for i in range(200))
        + "]\n"
    )
    write(repo / "many.yml", play * 80)
    got = catalog.scan(repo)["playbooks"][0]
    assert len(got["plays"]) < 80 and got["plays_more"] == 80 - len(got["plays"])
    assert len(json.dumps(got["plays"])) <= catalog.MAX_PLAYS_JSON + 2000
    assert len(got["plays"][0]["tags"]) == catalog.MAX_ITEMS
    assert len(got["plays"][0]["module_defaults"]["big"]) == catalog.MAX_TEXT
