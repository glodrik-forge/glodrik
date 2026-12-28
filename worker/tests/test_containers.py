# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How the worker runs podman (containers.py): podman's own message in the error when a container doesn't start,
masked; Glodrik's own images come back when missing, execution environments keep their pull policy."""

from __future__ import annotations

import pytest

from glodrik_worker import containers, inventory, projects, runner
from glodrik_worker.mask import Masker
from glodrik_worker.spec import parse_any

PID = "11111111-2222-3333-4444-555555555555"
# What podman prints when an image was pruned and can't be pulled again.
GONE = (
    'time="2026-12-09T09:11:29+01:00" level=warning msg="Failed, retrying in 1s ... (2/3)."\n'
    "Error: localhost/glodrik-management-ee:latest: image not known\n"
)


@pytest.fixture
def podman_fails(monkeypatch, tmp_path):
    """A podman that says GONE (and the token t0ken) on stderr and exits 125, as for a missing image."""
    fake = tmp_path / "podman"
    fake.write_text(f"#!/bin/sh\necho 'token t0ken' >&2\nprintf '%s' '{GONE}' >&2\nexit 125\n")
    fake.chmod(0o755)
    monkeypatch.setenv("GLODRIK_PODMAN", str(fake))
    return fake


def test_message_is_podmans_error_not_its_retries():
    assert containers.message(GONE) == "Error: localhost/glodrik-management-ee:latest: image not known"
    assert containers.message("one\n\ntwo\nthree\nfour\n") == "two three four"
    pasta = "Error: pasta failed with exit code 1:\nNo routable interface\n"
    assert containers.message(pasta) == "Error: pasta failed with exit code 1: No routable interface"


def test_run_raises_with_podmans_message(podman_fails):
    with pytest.raises(
        containers.PodmanError, match=r"starting x failed \(podman exit status 125\): Error: .*not known"
    ):
        containers.run([str(podman_fails), "run", "x"], "starting x")


def test_failure_is_podmans_masked_message_only(podman_fails, tmp_path, monkeypatch):
    monkeypatch.setenv("GLODRIK_PODMAN", str(podman_fails))
    proc = containers.start(containers.Container("x"), tmp_path, None)
    assert proc.wait() == 125
    masked = Masker(["t0ken"])
    assert containers.failure(tmp_path, 125, masked) == (
        "the container didn't run (podman exit status 125): Error: localhost/glodrik-management-ee:latest: "
        "image not known"
    )
    (tmp_path / containers.STDERR).write_text("Error: token t0ken\n")
    assert (
        containers.failure(tmp_path, 126, masked)
        == "the container didn't run (podman exit status 126): Error: token $masked$"
    )
    assert containers.failure(tmp_path, 1, masked) is None  # the container's own exit: its output isn't the error
    (tmp_path / containers.STDERR).write_text("")
    assert containers.failure(tmp_path, 125, masked) is None


def test_a_sync_whose_container_does_not_start_says_why(podman_fails, tmp_path, monkeypatch):
    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(tmp_path / "cache"))
    spec = parse_any(
        {
            "version": 1,
            "kind": "project_sync",
            "job_id": "j1",
            "project": {"id": PID, "url": "https://git.example.com/infra.git", "branch": "main"},
        }
    )
    jobdir = tmp_path / "job"
    jobdir.mkdir()
    result = projects.run_sync(spec, jobdir, 1000)
    assert result.status == "error" and result.rc == 125
    assert result.error == (
        "the container didn't run (podman exit status 125): Error: localhost/glodrik-management-ee:latest: "
        "image not known"
    )


def test_own_images_come_back_when_missing_execution_environments_keep_their_policy(tmp_path):
    spec = parse_any(
        {
            "version": 1,
            "kind": "project_sync",
            "job_id": "j1",
            "project": {"id": PID, "url": "https://git.example.com/infra.git", "branch": "main"},
        }
    )
    assert "--pull=missing" in containers.run_args(projects.sync_command(spec, tmp_path, tmp_path, 1000))
    assert "--pull=missing" in containers.run_args(projects.ee_command(tmp_path, 1000, ["git", "status"]))

    class Source:
        ee_image: str | None = None

    assert inventory.own_image(Source())  # type: ignore[arg-type]
    Source.ee_image = "quay.io/example/ee:1"
    assert not inventory.own_image(Source())  # type: ignore[arg-type]
    assert "--pull=never" in containers.run_args(
        runner._in_ee(
            type(
                "J",
                (),
                {"ee_image": "ee", "ee_pull": "never", "ee_registry": None, "roles_path": [], "collections_path": []},
            )(),
            tmp_path,
        )
    )  # type: ignore[arg-type]
