# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Execution environment images (images.py) with a fake podman: pull
policies, the registry login as a temporary auth file, the images a worker reports, inspections; and the spec.
tests/system/test_environments.py runs them with the real one."""

from __future__ import annotations

import json

import pytest
from test_spec_and_jobdir import project, spec

from glodrik_worker import images
from glodrik_worker.spec import SpecError

FAKE = """#!/bin/sh
# A fake podman: logs its arguments (and an auth file's content and mode) to $LOG.
echo "$*" >> "$LOG"
case "$1 $2" in
  "image exists") [ -e "$STATE/present" ] ;;
  "image inspect") echo "sha256:abc" ;;
  "pull "*)
    for a in "$@"; do
      if [ -n "$auth" ]; then cat "$a" >> "$LOG"; echo >> "$LOG"; stat -c %a "$a" >> "$LOG"; auth=; fi
      [ "$a" = "--authfile" ] && auth=1
    done
    [ -e "$STATE/pull-fails" ] && { echo "Error: unauthorized: access denied" >&2; exit 125; }
    touch "$STATE/present" ;;
  "images --format") cat "$STATE/images.json" ;;
  "create --pull=never") echo c0ffee ;;
  "run --rm") cat "$STATE/inspect.out" ;;
  "search --list-tags")
    [ -e "$STATE/search-fails" ] && { echo "Error: denied" >&2; exit 125; }
    printf '0.3.0\nlatest\n' ;;
esac
"""


@pytest.fixture
def podman(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    fake = tmp_path / "podman"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    log = tmp_path / "log"
    log.write_text("")
    monkeypatch.setenv("GLODRIK_PODMAN", str(fake))
    monkeypatch.setenv("LOG", str(log))
    monkeypatch.setenv("STATE", str(state))
    monkeypatch.setattr(images, "_prepared", set())

    class P:
        def calls(self):
            return log.read_text()

        def has(self, name):
            (state / name).touch()

        def put(self, name, text):
            (state / name).write_text(text)

    return P()


REG = images.Registry("quay.io", "robot", "s3cret-token")
USERNS = "keep-id:uid=1000,gid=1000"


def test_pull_policies(podman, tmp_path):
    work = tmp_path / "job"
    work.mkdir()
    with pytest.raises(images.PullError, match="never pulled"):
        images.ensure("quay.io/x/ee:1", "never", None, work)
    assert "pull" not in podman.calls()
    assert images.ensure("quay.io/x/ee:1", "missing", REG, work) is True  # not there: pulled, logged in
    calls = podman.calls()
    assert "pull -q --authfile" in calls and calls.rstrip().endswith("600")
    auth = json.loads(next(line for line in calls.splitlines() if line.startswith("{")))
    assert auth == {"auths": {"quay.io": {"auth": "cm9ib3Q6czNjcmV0LXRva2Vu"}}}  # robot:s3cret-token
    assert list(work.iterdir()) == []  # the auth file is gone
    assert images.ensure("quay.io/x/ee:1", "missing", REG, work) is False  # there now
    assert images.ensure("quay.io/x/ee:1", "never", None, work) is False
    assert images.ensure("quay.io/x/ee:1", "always", None, work) is True
    assert podman.calls().count("pull -q") == 2 and podman.calls().splitlines()[-1] == "pull -q quay.io/x/ee:1"


def test_a_pull_that_fails(podman, tmp_path):
    podman.has("pull-fails")
    with pytest.raises(images.PullError, match="pulling quay.io/x/ee:1 failed: Error: unauthorized"):
        images.ensure("quay.io/x/ee:1", "always", REG, tmp_path)
    assert not (tmp_path / "registry-auth.json").exists()


def test_an_image_is_prepared_once(podman, tmp_path):
    """podman copies the image's files for the job's user mapping before the job's own containers start."""
    steps: list[str] = []
    images.own("quay.io/x/broker:1", 1000, tmp_path, steps.append)
    assert steps == ["Pulling the image quay.io/x/broker:1", "Preparing the image quay.io/x/broker:1"]
    calls = podman.calls()
    assert f"create --pull=never --network none --userns {USERNS} quay.io/x/broker:1 true" in calls
    assert "rm c0ffee" in calls
    images.own("quay.io/x/broker:1", 1000, tmp_path, steps.append)  # there and prepared: nothing to wait for
    assert len(steps) == 2 and podman.calls().count("create ") == 1
    images.prepare("quay.io/x/broker:1", 65532)  # another mapping is another copy
    assert podman.calls().count("create ") == 2


def test_local_images(podman):
    podman.put(
        "images.json",
        json.dumps(
            [
                {"Names": ["quay.io/x/ee:1", "quay.io/x/ee:latest"], "Digest": "sha256:aa"},
                {"Names": None, "Digest": "sha256:bb"},
            ]
        ),
    )  # dangling: no name
    assert images.local_images() == [
        {"image": "quay.io/x/ee:1", "digest": "sha256:aa"},
        {"image": "quay.io/x/ee:latest", "digest": "sha256:aa"},
    ]


def test_inspection(podman, tmp_path):
    podman.has("present")
    podman.put(
        "inspect.out",
        "a warning\n"
        + json.dumps(
            {
                "python": "3.12.1",
                "ansible_core": "2.16.14",
                "ansible_runner": "2.4.2",
                "os": "RHEL 9",
                "tools": {"ssh": True, "setsid": True},
                "collections": [
                    {"name": "ansible._protomatter", "version": "*", "path": "/x"},
                    {"name": "community.general", "version": "9.0.0", "path": "/usr/share"},
                ],
            }
        )
        + "\n",
    )
    found = images.inspect("quay.io/x/ee:1", "missing", None, tmp_path, 1000)
    assert found["ansible_core"] == "2.16.14" and found["digest"] == "sha256:abc"
    assert found["collections"] == [{"name": "community.general", "version": "9.0.0"}]
    assert f"run --rm --pull=never --network none --userns {USERNS} quay.io/x/ee:1 sh -c" in podman.calls()
    podman.put("inspect.out", '{"error": "ansible-playbook is not in the image"}\n')
    with pytest.raises(images.InspectError, match="ansible-playbook is not in the image"):
        images.inspect("quay.io/x/ee:1", "missing", None, tmp_path, 1000)
    podman.put("inspect.out", "")
    with pytest.raises(images.InspectError, match="no result"):
        images.inspect("quay.io/x/ee:1", "missing", None, tmp_path, 1000)


def test_inspection_script_is_shell():
    text = images.INSPECT.read_text()
    assert text.splitlines()[0].startswith("#") and "ansible-galaxy" in text and "exec $py -" in text


def test_spec(tmp_path):
    s = spec(lambda d: d.update(project_dir=str(project(tmp_path))))
    assert (s.ee_pull, s.ee_registry) == ("never", None)  # before execution environments: never pulled
    s = spec(
        lambda d: d.update(
            ee_pull="always", ee_registry={"host": "quay.io:443", "username": "robot", "password": "s3cret-token"}
        )
    )
    assert s.ee_pull == "always" and s.ee_registry.host == "quay.io:443"
    assert "s3cret-token" in s.secrets()  # masked
    for bad in (
        {"ee_pull": "sometimes"},
        {"ee_registry": {"host": "https://quay.io", "username": "r", "password": "p"}},
        {"ee_registry": {"host": "quay.io", "username": "", "password": "p"}},
        {"ee_registry": "x"},
    ):
        with pytest.raises(SpecError, match="ee_"):
            spec(lambda d, bad=bad: d.update(bad))


def test_tags(podman):
    """Glodrik's releases are the management EE's tags (the API's updates.py)."""
    assert images.tags("ghcr.io/x/ee") == ["0.3.0", "latest"]
    assert podman.calls().rstrip().endswith("ghcr.io/x/ee")
    podman.has("search-fails")
    with pytest.raises(images.TagsError, match="denied"):
        images.tags("ghcr.io/x/ee")


def test_the_heartbeat_reports_the_tags(podman):
    from glodrik_worker.serve import Heartbeat, Worker
    from test_projects import FakeApi

    sent = []
    api = FakeApi({"state": "online"})
    api.release_tags = lambda image, tags, error=None: sent.append((image, tags, error))
    hb = Heartbeat(Worker(api, None, "p", "w2", "all"), None)
    hb.list_tags("ghcr.io/x/ee")
    podman.has("search-fails")
    hb.list_tags("ghcr.io/x/ee")
    assert sent[0] == ("ghcr.io/x/ee", ["0.3.0", "latest"], None)
    assert sent[1][1] == [] and "denied" in sent[1][2]
