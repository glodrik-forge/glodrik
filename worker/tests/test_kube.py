# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pods for containers (kube.py): what the pod's definition holds and how commands run in it. Running them needs a
cluster; the system tests run with podman."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import types

import pytest

from glodrik_worker import kube
from glodrik_worker.containers import NO_NETWORK, Container, Mount
from glodrik_worker.spec import Registry


def test_pod_holds_no_secrets_and_gets_its_network_label(tmp_path, monkeypatch):
    monkeypatch.delenv("GLODRIK_KUBE_UID", raising=False)
    monkeypatch.delenv("GLODRIK_KUBE_NODE", raising=False)
    jobdir, cache = tmp_path / "job", tmp_path / "cache"
    jobdir.mkdir()
    cache.mkdir()
    (jobdir / "secret").write_text("x")
    c = Container(
        "ee:1",
        ("ansible-galaxy", "install"),
        name="glodrik-job-J1-Requirements",
        network=NO_NETWORK,
        mounts=(Mount(jobdir, "/runner", read_only=True), Mount(cache, "/cache", read_only=True, shared=True)),
        env=(("ANSIBLE_HOME", "/tmp/a"), ("GALAXY_TOKEN", None)),
        workdir="/runner/project",
    )
    pod = kube.manifest(kube.pod_name(c.name), [("main", c)])
    assert pod["metadata"]["name"] == "glodrik-job-j1-requirements"
    assert pod["metadata"]["labels"]["glodrik.com/network"] == "none"
    spec = pod["spec"]
    assert spec["automountServiceAccountToken"] is False and spec["restartPolicy"] == "Never"
    assert spec["securityContext"] == {"runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}}
    main = spec["containers"][0]
    assert main["command"][-1].endswith("exec sleep infinity") and "workingDir" not in main
    assert main["env"] == [{"name": "ANSIBLE_HOME", "value": "/tmp/a"}]  # the token goes in as a file
    assert main["securityContext"]["capabilities"] == {"drop": ["ALL"]}
    mounts = {m["mountPath"]: m for m in main["volumeMounts"]}
    assert mounts["/runner"]["readOnly"] is False  # the worker's copy goes in through exec
    assert mounts["/cache"]["readOnly"] is True  # nothing to copy in: stays read-only
    assert kube.ENV_DIR in mounts
    volumes = {v["name"]: v for v in spec["volumes"]}
    assert volumes[mounts["/runner"]["name"]]["emptyDir"] == {"medium": "Memory"}
    assert volumes[mounts["/cache"]["name"]]["emptyDir"] == {}


def test_pod_with_network_on_a_node_with_a_user(tmp_path, monkeypatch):
    monkeypatch.setenv("GLODRIK_KUBE_UID", "65532")
    monkeypatch.setenv("GLODRIK_KUBE_NODE", "node-2")
    pod = kube.manifest("p", [("main", Container("mgmt:1", own_image=True, pull="always"))])
    assert "glodrik.com/network" not in pod["metadata"]["labels"]
    assert pod["spec"]["securityContext"]["runAsUser"] == 65532
    term = pod["spec"]["affinity"]["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]
    assert term["nodeSelectorTerms"][0]["matchFields"][0] == {
        "key": "metadata.name",
        "operator": "In",
        "values": ["node-2"],
    }
    assert pod["spec"]["containers"][0]["imagePullPolicy"] == "IfNotPresent"  # Glodrik's own image


def test_unnamed_pods_get_unique_names():
    assert kube.pod_name(None) != kube.pod_name(None)
    assert len(kube.pod_name("x" * 100)) == 63


def test_command_reads_secrets_and_changes_directory(tmp_path):
    plain = Container("ee", ("ansible", "--version"))
    assert kube.command(plain) == ["ansible", "--version"]
    c = Container("ee", ("sh", "-c", 'echo "$TOKEN"; pwd'), env=(("TOKEN", None),), workdir=str(tmp_path))
    (tmp_path / "env").write_text("TOKEN='a b'\n")
    cmd = kube.command(c)
    assert cmd[:2] == ["sh", "-c"] and cmd[3] == str(tmp_path)
    script = cmd[2].replace(kube.ENV_DIR, str(tmp_path))
    out = subprocess.run(["sh", "-c", script, *cmd[3:]], capture_output=True, text=True).stdout
    assert out.splitlines() == ["a b", str(tmp_path)]
    # Commands appended to the session's command (as the vault scan does) run there too.
    prefix = kube.command(Container("ee", workdir=str(tmp_path)))
    assert subprocess.run([*prefix, "pwd"], capture_output=True, text=True).stdout.strip() == str(tmp_path)


def test_scripts_run_in_old_pythons_too(tmp_path):
    """The scripts run with the container's Python; here with the worker's, through the same command."""
    src, dst = tmp_path / "src", tmp_path / "dst"
    (src / "a").mkdir(parents=True)
    (src / "a" / "f").write_text("hello")
    tar = subprocess.run([sys.executable, "-c", kube.TAR, str(src)], capture_output=True, check=True).stdout
    subprocess.run([sys.executable, "-c", kube.UNTAR, str(dst)], input=tar, check=True)
    assert (dst / "a" / "f").read_text() == "hello"


def test_mirror_keeps_files_in_their_directory(tmp_path):
    m = kube.Mirror.__new__(kube.Mirror)
    m.paths = {"/runner/artifacts": tmp_path / "artifacts"}
    assert m.local("/runner/artifacts/j1/job_events/1-a.json") == (tmp_path / "artifacts/j1/job_events/1-a.json")
    assert m.local("/runner/artifacts/../secrets/x") is None
    assert m.local("/runner/other") is None


def test_job_pod_runs_the_steps_before_the_playbook_in_the_ee(tmp_path, monkeypatch):
    eedir, brokerdir, shared = tmp_path / "ee", tmp_path / "broker", tmp_path / "shared"
    for d in (eedir, brokerdir, shared):
        d.mkdir()
    (eedir / "project").mkdir()
    (brokerdir / "key").write_text("x")
    monkeypatch.setenv("GLODRIK_KUBE_NAMESPACE", "jobs")
    uploads: list[tuple[str, str]] = []
    monkeypatch.setattr(kube, "create", lambda name, members: None)
    monkeypatch.setattr(kube, "wait_ready", lambda name, timeout: None)
    monkeypatch.setattr(kube, "upload", lambda pod, member, source, target: uploads.append((member, target)))
    monkeypatch.setattr(kube, "Mirror", lambda pod, member, paths: None)
    monkeypatch.setattr(kube.subprocess, "Popen", lambda *a, **k: types.SimpleNamespace(stdout=None))
    broker = Container(
        "broker:1", name="glodrik-job-J1-broker", mounts=(Mount(brokerdir, "/broker"), Mount(shared, "/cp"))
    )
    ee = Container(
        "ee:1",
        ("ansible-runner", "run"),
        name="glodrik-job-J1-ee",
        mounts=(Mount(eedir, "/runner"), Mount(shared, "/cp", read_only=True)),
    )
    pod = kube.JobPod(broker, ee, 1)
    step = Container("ee:1", ("ansible-playbook", "--list-hosts"), mounts=(Mount(eedir, "/runner", read_only=True),))
    for _ in range(2):
        with pod.session(step) as argv:
            assert argv == kube.exec_args(pod.name, "ee", ["ansible-playbook", "--list-hosts"])
    assert uploads == [("ee", "/runner")]  # once
    for wrong in (
        Container("other:1", mounts=step.mounts),
        Container("ee:1", mounts=(Mount(eedir, "/runner"),)),  # would write
        Container("ee:1", mounts=(Mount(brokerdir, "/broker", read_only=True),)),  # not the EE's
        Container("ee:1", env=(("TOKEN", None),)),  # a secret would stay in the EE
    ):
        with pytest.raises(ValueError), pod.session(wrong):
            pass
    shared.joinpath("status.json").write_text("{}")  # the broker's, mirrored to the worker
    pod.start_broker({"/cp": shared})
    pod.start_ee(False)
    assert uploads == [("ee", "/runner"), ("broker", "/broker")]


def test_pods_carry_their_worker_which_removes_them_when_it_starts(monkeypatch):
    monkeypatch.setenv("GLODRIK_KUBE_NAMESPACE", "jobs")
    monkeypatch.setenv("GLODRIK_WORKER_NAME", "glodrik-worker-0.jobs.svc")
    pod = kube.manifest("p", [("main", Container("ee:1"))])
    assert pod["metadata"]["labels"][kube.WORKER_LABEL] == "glodrik-worker-0.jobs.svc"
    monkeypatch.setenv("GLODRIK_WORKER_NAME", "-a worker/" + "x" * 80)
    assert kube.worker() == "a-worker-" + "x" * 53
    ran: list[list[str]] = []
    monkeypatch.setattr(kube.subprocess, "run", lambda argv, **k: ran.append(argv))
    kube.remove_leftovers()
    assert ran[0][-4:] == ["-l", f"{kube.WORKER_LABEL}={kube.worker()}", "--ignore-not-found", "--wait=false"]


def test_the_ee_is_pulled_as_its_policy_says_with_a_login_that_goes_with_the_pod(monkeypatch):
    monkeypatch.setenv("GLODRIK_KUBE_NAMESPACE", "jobs")
    login = Registry("registry.example.com", "robot", "s3cret")
    ee = Container("registry.example.com/ee:1", pull="never", registry=login)
    broker = Container("broker:1", own_image=True)
    pod = kube.manifest("p", [("broker", broker), ("ee", ee)])
    assert [c["imagePullPolicy"] for c in pod["spec"]["containers"]] == ["IfNotPresent", "Never"]
    assert pod["spec"]["imagePullSecrets"] == [{"name": "p-pull"}]
    assert "s3cret" not in json.dumps(pod) and "s3cret" not in repr(ee)
    calls: list[tuple[list[str], str | None]] = []

    def run(argv, input=None, **k):
        calls.append((argv, input))
        return subprocess.CompletedProcess(argv, 0, "uid-1" if "create" in argv else "", "")

    monkeypatch.setattr(kube.subprocess, "run", run)
    kube.create("p", [("broker", broker), ("ee", ee)])
    secret, created, patched = calls
    data = json.loads(secret[1])
    assert data["kind"] == "Secret" and data["metadata"]["labels"][kube.WORKER_LABEL] == kube.worker()
    auths = json.loads(base64.b64decode(data["data"][".dockerconfigjson"]))["auths"]
    assert auths == login.auth() and json.loads(created[1])["kind"] == "Pod"
    owner = json.loads(patched[0][-1])["metadata"]["ownerReferences"][0]
    assert patched[0][3:5] == ["patch", "secret"] and owner["uid"] == "uid-1" and owner["name"] == "p"
    calls.clear()
    kube.create("q", [("main", Container("ee:1"))])  # no login: the pod only
    assert len(calls) == 1 and "imagePullSecrets" not in json.loads(calls[0][1])["spec"]


def test_clones_come_from_the_workers_volume_on_its_node(tmp_path, monkeypatch):
    cache, eedir = tmp_path / "projects", tmp_path / "ee"
    (cache / "P1").mkdir(parents=True)
    (cache / "P1" / "HEAD").write_text("x")
    eedir.mkdir()
    (eedir / "f").write_text("x")
    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(cache))
    monkeypatch.setenv("GLODRIK_KUBE_NAMESPACE", "jobs")
    c = Container(
        "mgmt:1",
        own_image=True,
        mounts=(Mount(eedir, "/runner"), Mount(cache / "P1", "/cache/repo", read_only=True, shared=True)),
    )
    monkeypatch.delenv("GLODRIK_KUBE_CACHE_CLAIM", raising=False)
    assert kube.claimed(c.mounts[1]) is None  # without a volume: copied in and out
    monkeypatch.setenv("GLODRIK_KUBE_CACHE_CLAIM", "glodrik-worker-0-projects")
    monkeypatch.delenv("GLODRIK_KUBE_NODE", raising=False)
    with pytest.raises(kube.PodmanError, match="GLODRIK_KUBE_NODE"):
        kube.manifest("p", [("main", c)])
    monkeypatch.setenv("GLODRIK_KUBE_NODE", "node-1")
    pod = kube.manifest("p", [("main", c)])
    assert {"name": "clones", "persistentVolumeClaim": {"claimName": "glodrik-worker-0-projects"}} in pod["spec"][
        "volumes"
    ]
    clone = next(m for m in pod["spec"]["containers"][0]["volumeMounts"] if m["mountPath"] == "/cache/repo")
    assert clone == {"name": "clones", "mountPath": "/cache/repo", "subPath": "P1", "readOnly": True}
    uploads: list[str] = []
    monkeypatch.setattr(kube, "upload", lambda pod, member, source, target: uploads.append(target))
    monkeypatch.setattr(kube, "download", lambda pod, member, target, source: uploads.append(f"back {target}"))
    kube.fill("p", "main", c)
    kube.fetch("p", "main", c)
    assert uploads == ["/runner", "back /runner"]  # the clone stays where it is
    assert kube.claimed(Mount(tmp_path / "elsewhere", "/x", shared=True)) is None


def test_removed_pods_are_gone_before_their_name_is_used_again(monkeypatch):
    """Steps of one job reuse pod names (a sync's tag listing, a Library sync's steps): deleting waits until the pod
    and its pull secret are gone, as podman rm does, or the next step's pod is refused ("object is being deleted")."""
    from glodrik_worker import containers

    monkeypatch.setenv("GLODRIK_RUNTIME", "kubernetes")
    monkeypatch.setenv("GLODRIK_KUBE_NAMESPACE", "jobs")
    ran: list[list[str]] = []
    monkeypatch.setattr(kube.subprocess, "run", lambda argv, **k: ran.append(argv))
    kube.delete("glodrik-job-1-tags")
    containers.remove("glodrik-job-1-library")
    containers.stop("glodrik-job-2", 10)
    assert ran[0][-5:] == [
        "delete",
        "pod/glodrik-job-1-tags",
        "secret/glodrik-job-1-tags-pull",
        "--ignore-not-found",
        "--wait=true",
    ]
    assert ran[1][-4:] == ["secret/glodrik-job-1-library-pull", "--ignore-not-found", "--wait=true", "--grace-period=5"]
    assert ran[2][-5:] == [
        "pod/glodrik-job-2",
        "secret/glodrik-job-2-pull",
        "--ignore-not-found",
        "--wait=true",
        "--grace-period=10",
    ]
