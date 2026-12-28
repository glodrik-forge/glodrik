# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Playbook tags from ansible-playbook --list-tags (tags.py)."""

import os
import shutil
import subprocess

import pytest

from glodrik_worker import containers, tags

OUTPUT = """
playbook: site.yml

  play #1 (all): Provision instances\tTAGS: [provision]
      TASK TAGS: [dynamic, imported, provision, setup, web]

  play #2 (db): \tTAGS: []
      TASK TAGS: [always]

playbook: other.yml

  play #1 (web): Deploy\tTAGS: []
      TASK TAGS: []
"""


def test_parse_list_tags():
    """Each playbook's plays with every tag of the play and its tasks; a play without a name by its hosts."""
    assert tags.parse_list_tags(OUTPUT) == {
        "site.yml": [
            {"play": "Provision instances", "tags": ["dynamic", "imported", "provision", "setup", "web"]},
            {"play": "db", "tags": ["always"]},
        ],
        "other.yml": [{"play": "Deploy", "tags": []}],
    }


def test_error_of():
    assert (
        tags.error_of("[WARNING]: x\n[ERROR]: The role 'missing' was not found in: a:b\nOrigin: x")
        == "The role 'missing' was not found in: a:b"
    )
    assert tags.error_of("ERROR! the role 'x' was not found") == "the role 'x' was not found"


def test_add_sets_tags_or_errors(monkeypatch, tmp_path):
    """The batch first; when it fails, one by one: a broken playbook gets its error, the others their tags."""
    calls = []

    def run(c, timeout):
        cmd = containers.run_args(c)
        calls.append(cmd)
        if "--list-tags" in cmd:
            return 1, "", "[ERROR]: broken"
        marked = (
            f"\n{tags._MARK}site.yml\n{OUTPUT.split('playbook: other.yml')[0]}{tags._RC}0\n"
            f"\n{tags._MARK}broken.yml\n[ERROR]: The role 'missing' was not found\n{tags._RC}1\n"
            f"\n{tags._MARK}late.yml\n"
        )  # cut off by the budget
        return 0, marked, ""

    monkeypatch.setattr(tags, "_run", run)
    playbooks = [{"path": "site.yml"}, {"path": "broken.yml"}, {"path": "late.yml"}]
    assert tags.add(playbooks, tmp_path, 1000, "ee", False, "j1") is None
    assert playbooks[0]["tags"][0] == {
        "play": "Provision instances",
        "tags": ["dynamic", "imported", "provision", "setup", "web"],
    }
    assert playbooks[1] == {"path": "broken.yml", "tags_error": "The role 'missing' was not found"}
    assert playbooks[2] == {"path": "late.yml"}
    assert len(calls) == 2 and calls[1][-4:] == ["sh", "site.yml", "broken.yml", "late.yml"]
    cmd = calls[0]
    assert "--network" in cmd and cmd[cmd.index("--network") + 1] == "none"
    assert f"{tmp_path}:/cache:ro,z" in cmd and "ANSIBLE_ROLES_PATH=/cache/repo/roles:" + tags.DEFAULT_ROLES in cmd


def test_add_says_why_nothing_was_listed(monkeypatch, tmp_path):
    monkeypatch.setattr(tags, "_run", lambda c, timeout: (125, "", "trying\nError: no space left on device\n"))
    playbooks = [{"path": "site.yml"}]
    assert tags.add(playbooks, tmp_path, 1000, "ee", False, "j1") == "Error: no space left on device"

    def no_pod(c, timeout):
        raise containers.PodmanError("the pod didn't start")

    monkeypatch.setattr(tags, "_run", no_pod)
    assert tags.add(playbooks, tmp_path, 1000, "ee", False, "j1") == "the pod didn't start"
    assert playbooks == [{"path": "site.yml"}]


@pytest.mark.skipif(not shutil.which("ansible-playbook"), reason="needs ansible-playbook")
def test_one_by_one_with_ansible(tmp_path):
    """The one-by-one script against a real ansible-playbook."""
    (tmp_path / "a.yml").write_text(
        "- name: Provision instances\n  hosts: all\n  tags: [provision]\n  tasks:\n"
        "    - debug: msg=hi\n      tags: [web]\n"
    )
    (tmp_path / "broken.yml").write_text("- hosts: all\n  roles: [missingrole]\n")
    out = subprocess.run(
        ["sh", "-c", tags.ONE_BY_ONE, "sh", "a.yml", "broken.yml"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env={"PATH": os.environ["PATH"], "ANSIBLE_NOCOLOR": "1", "HOME": str(tmp_path)},
    ).stdout
    found = tags.parse_one_by_one(out)
    assert found["a.yml"] == {"tags": [{"play": "Provision instances", "tags": ["provision", "web"]}]}
    assert "missingrole" in found["broken.yml"]["error"]
