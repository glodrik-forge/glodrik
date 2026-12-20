# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Containers as Kubernetes pods (GLODRIK_RUNTIME=kubernetes), driven with kubectl.

A container (containers.Container) becomes a pod in the jobs' namespace (GLODRIK_KUBE_NAMESPACE) whose container
sleeps; the command then runs with `kubectl exec`. The pod's definition holds no secret, as it is stored in etcd:
the worker's directories that a container mounts go in as a tar stream through `exec` (unpacked by the container's own
Python), come back the same way when the command ends, and secret variables (an env value of None) go in as a file
the command reads. Files the worker needs while the command runs (ansible-runner's events) are mirrored to the
worker's directory as the container writes them (MIRROR). The project clones are the exception when the worker has a
volume for them (claimed): the pods mount it. A container without network gets the label glodrik.com/network=none,
which a NetworkPolicy without rules for it cuts off.

The worker's service account may create, read, delete and exec into pods, and handle the pods' pull secrets, in that
namespace only: the workers' own, which holds nothing but them and their pods.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import tarfile
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import IO, cast

from .containers import NO_NETWORK, Container, Mount, PodmanError
from .images import PullError
from .spec import Registry

ENV_DIR = "/run/glodrik-env"
# The container waits for the worker's commands. Under a user ID without an entry in /etc/passwd (OpenShift's
# random ones), it adds one first where the image lets it, as execution environments' entrypoints do: ssh and Ansible
# need one, and the commands come with exec, past the image's entrypoint.
SLEEP = (
    "sh",
    "-c",
    "if ! id -un >/dev/null 2>&1 && [ -w /etc/passwd ]; then "
    'echo "glodrik:x:$(id -u):0:Glodrik:${HOME:-/tmp}:/bin/sh" >> /etc/passwd; fi; exec sleep infinity',
)
# Waiting reasons of a container that won't start on its own: its image, or something else.
PULL_FAILED = ("ErrImagePull", "ImagePullBackOff", "ErrImageNeverPull", "InvalidImageName")
FAILED = (*PULL_FAILED, "CreateContainerConfigError", "CreateContainerError")
# images.PULL_POLICIES as Kubernetes has them
PULL_POLICY = {"always": "Always", "missing": "IfNotPresent", "never": "Never"}
NAME_RE = re.compile(r"[^a-z0-9-]+")

# Runs Python from whatever the image has: execution environments differ in where their Python is.
PYTHON = (
    "for p in python3 /usr/libexec/platform-python python3.13 python3.12 python3.11 python3.10 python3.9; do "
    'command -v "$p" >/dev/null 2>&1 && exec "$p" "$@"; done; echo "no python3 in the image" >&2; exit 127'
)
UNTAR = (
    "import sys, tarfile\n"
    "t = tarfile.open(fileobj=sys.stdin.buffer, mode='r|*')\n"
    "t.extractall(sys.argv[1], **({'filter': 'data'} if hasattr(tarfile, 'data_filter') else {}))\n"
)
TAR = (
    "import os, sys, tarfile\n"
    "t = tarfile.open(fileobj=sys.stdout.buffer, mode='w|')\n"
    "os.chdir(sys.argv[1])\n"
    "for name in sorted(os.listdir('.')):\n"
    "    t.add(name)\n"
    "t.close()\n"
)
# One JSON line per file under the given directories that is new or changed: {"p": path, "d": base64 content}.
# Files ending in -partial.json are skipped (ansible-runner renames them when they're complete).
MIRROR = (
    "import base64, json, os, sys, time\n"
    "seen = {}\n"
    "while True:\n"
    "    for top in sys.argv[1:]:\n"
    "        for root, dirs, files in os.walk(top):\n"
    "            for f in files:\n"
    "                if f.endswith('-partial.json'):\n"
    "                    continue\n"
    "                p = os.path.join(root, f)\n"
    "                try:\n"
    "                    st = os.stat(p)\n"
    "                    key = (st.st_size, st.st_mtime_ns)\n"
    "                    if seen.get(p) == key:\n"
    "                        continue\n"
    "                    with open(p, 'rb') as fh:\n"
    "                        data = fh.read()\n"
    "                except OSError:\n"
    "                    continue\n"
    "                seen[p] = key\n"
    "                print(json.dumps({'p': p, 'd': base64.b64encode(data).decode()}), flush=True)\n"
    "    time.sleep(0.2)\n"
)


def kubectl() -> str:
    return os.environ.get("GLODRIK_KUBECTL", "kubectl")


def namespace() -> str:
    ns = os.environ.get("GLODRIK_KUBE_NAMESPACE")
    if not ns:
        raise PodmanError("GLODRIK_KUBE_NAMESPACE isn't set: the namespace the jobs' pods run in")
    return ns


WORKER_LABEL = "glodrik.com/worker"


def worker() -> str:
    """The worker as a label value: its name, stable across restarts (a StatefulSet's pod name)."""
    name = os.environ.get("GLODRIK_WORKER_NAME") or socket.gethostname()
    return re.sub(r"[^A-Za-z0-9_.-]", "-", name)[:63].strip("-_.") or "worker"


def remove_leftovers() -> None:
    """The pods (and their pull secrets) this worker started before it stopped (they outlive it), at its start."""
    subprocess.run(
        _kubectl("delete", "pod,secret", "-l", f"{WORKER_LABEL}={worker()}", "--ignore-not-found", "--wait=false"),
        capture_output=True,
    )


def _kubectl(*args: str) -> list[str]:
    return [kubectl(), "-n", namespace(), *args]


def python(code: str, *args: str) -> list[str]:
    """code run by the image's Python, with args."""
    return ["sh", "-c", PYTHON, "sh", "-c", code, *args]


def pod_name(name: str | None) -> str:
    """A name Kubernetes accepts (lowercase letters, digits, dashes, at most 63), unique if none is given."""
    if not name:
        return f"glodrik-{uuid.uuid4().hex[:16]}"
    return NAME_RE.sub("-", name.lower()).strip("-")[:63].rstrip("-")


def claimed(m: Mount) -> str | None:
    """Where a project clone is on the worker's volume (GLODRIK_KUBE_CACHE_CLAIM, mounted at the worker's
    GLODRIK_PROJECT_CACHE), which the pod mounts too: no copy in or out. None for the other directories."""
    from .projects import cache_root

    if not m.shared or not os.environ.get("GLODRIK_KUBE_CACHE_CLAIM"):
        return None
    try:
        return m.source.resolve().relative_to(cache_root().resolve()).as_posix()
    except ValueError:
        return None


def _volume_name(source: Path, sources: list[Path]) -> str:
    return f"v{sources.index(source)}"


def manifest(name: str, members: Sequence[tuple[str, Container]]) -> dict:
    """The pod for members ((container name, container), sharing the pod's network): each sleeps until the worker
    runs its command with exec. Each directory of the worker's becomes an emptyDir, shared by the members that mount
    it; in memory unless it's shared with other jobs (the project clones), which may be large. The clones come from
    the worker's volume instead if it has one (claimed)."""
    sources: list[Path] = []
    for _, c in members:
        for m in c.mounts:
            if m.source not in sources:
                sources.append(m.source)
    shared = {m.source for _, c in members for m in c.mounts if m.shared}
    on_claim = {m.source: path for _, c in members for m in c.mounts if (path := claimed(m)) is not None}
    volumes: list[dict] = [
        {"name": _volume_name(s, sources), "emptyDir": {} if s in shared else {"medium": "Memory"}}
        for s in sources
        if s not in on_claim
    ]
    if on_claim:
        if not os.environ.get("GLODRIK_KUBE_NODE"):
            raise PodmanError("GLODRIK_KUBE_NODE isn't set: pods with the worker's volume must run on its node")
        volumes.append(
            {"name": "clones", "persistentVolumeClaim": {"claimName": os.environ["GLODRIK_KUBE_CACHE_CLAIM"]}}
        )
    needs_env = any(v is None for _, c in members for _, v in c.env)
    if needs_env:
        volumes.append({"name": "env", "emptyDir": {"medium": "Memory"}})
    containers = []
    for cname, c in members:
        mounts = [
            # A copy goes in through exec, so the mount must be writable in the pod; read-only stays read-only where
            # the worker puts nothing in (the broker's shared directory, in the EE) or it's on the worker's volume.
            {"name": "clones", "mountPath": m.target, "subPath": on_claim[m.source], "readOnly": m.read_only}
            if m.source in on_claim
            else {
                "name": _volume_name(m.source, sources),
                "mountPath": m.target,
                "readOnly": m.read_only and not _filled(m),
            }
            for m in c.mounts
        ]
        if needs_env:
            mounts.append({"name": "env", "mountPath": ENV_DIR})
        spec: dict = {
            "name": cname,
            "image": c.image,
            "imagePullPolicy": "IfNotPresent" if c.own_image else PULL_POLICY[c.pull],
            "command": list(SLEEP),
            "env": [{"name": k, "value": v} for k, v in c.env if v is not None],
            "volumeMounts": mounts,
            "securityContext": {
                "allowPrivilegeEscalation": False,
                "capabilities": {"drop": ["ALL"]},
            },
        }
        containers.append(spec)
    security: dict = {"runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}}
    if uid := os.environ.get("GLODRIK_KUBE_UID"):  # plain Kubernetes; OpenShift picks one from the namespace's range
        security |= {"runAsUser": int(uid), "runAsGroup": int(uid), "fsGroup": int(uid)}
    labels = {"app.kubernetes.io/managed-by": "glodrik-worker", WORKER_LABEL: worker()}
    if all(c.network == NO_NETWORK for _, c in members):
        labels["glodrik.com/network"] = "none"
    spec_out: dict = {
        "restartPolicy": "Never",
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "terminationGracePeriodSeconds": 5,
        "securityContext": security,
        "containers": containers,
        "volumes": volumes,
    }
    if node := os.environ.get("GLODRIK_KUBE_NODE"):  # beside the worker, whose volume has the project clones
        spec_out["affinity"] = {
            "nodeAffinity": {
                "requiredDuringSchedulingIgnoredDuringExecution": {
                    "nodeSelectorTerms": [
                        {"matchFields": [{"key": "metadata.name", "operator": "In", "values": [node]}]}
                    ]
                }
            }
        }
    if _registries(members):
        spec_out["imagePullSecrets"] = [{"name": pull_secret(name)}]
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "labels": labels}, "spec": spec_out}


def pull_secret(pod: str) -> str:
    return f"{pod}-pull"


def _registries(members: Sequence[tuple[str, Container]]) -> list[Registry]:
    return [c.registry for _, c in members if c.registry is not None and not c.own_image]


def _filled(m) -> bool:
    """Whether the worker puts the directory's content into the pod: it has any."""
    try:
        return any(m.source.iterdir())
    except OSError:
        return False


def _create(obj: dict) -> str:
    """Creates obj; its uid."""
    r = subprocess.run(
        _kubectl("create", "-f", "-", "-o", "jsonpath={.metadata.uid}"),
        input=json.dumps(obj),
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise PodmanError(f"creating the {obj['kind'].lower()} failed: {(r.stderr or r.stdout).strip()[-500:]}")
    return r.stdout.strip()


def create(name: str, members: Sequence[tuple[str, Container]]) -> None:
    """The pod for members (manifest), with the registry logins its images are pulled with as a secret of its own,
    which Kubernetes removes with the pod."""
    registries = _registries(members)
    if not registries:
        _create(manifest(name, members))
        return
    auths = {host: auth for r in registries for host, auth in r.auth().items()}
    secret = pull_secret(name)
    _create(
        {
            "apiVersion": "v1",
            "kind": "Secret",
            "type": "kubernetes.io/dockerconfigjson",
            "metadata": {"name": secret, "labels": {WORKER_LABEL: worker()}},
            "data": {".dockerconfigjson": base64.b64encode(json.dumps({"auths": auths}).encode()).decode()},
        }
    )
    try:
        uid = _create(manifest(name, members))
        owner = {"apiVersion": "v1", "kind": "Pod", "name": name, "uid": uid}
        r = subprocess.run(
            _kubectl(
                "patch",
                "secret",
                secret,
                "--type",
                "merge",
                "-p",
                json.dumps({"metadata": {"ownerReferences": [owner]}}),
            ),
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            delete(name)
            raise PodmanError(f"the pull secret couldn't be tied to its pod: {(r.stderr or r.stdout).strip()[-500:]}")
    except BaseException:
        subprocess.run(_kubectl("delete", "secret", secret, "--ignore-not-found", "--wait=false"), capture_output=True)
        raise


def status(name: str) -> dict:
    r = subprocess.run(_kubectl("get", "pod", name, "-o", "json"), capture_output=True, text=True)
    if r.returncode != 0:
        return {}
    try:
        return json.loads(r.stdout).get("status") or {}
    except ValueError:
        return {}


# The image digests (image name → digest) the pods started with, for images.digest() and the heartbeat.
digests: dict[str, str] = {}


def wait_ready(name: str, timeout: float) -> None:
    """Until all the pod's containers run; PodmanError with Kubernetes' reason if one can't start."""
    deadline = time.monotonic() + timeout
    while True:
        st = status(name)
        statuses = st.get("containerStatuses") or []
        for cs in statuses:
            waiting = (cs.get("state") or {}).get("waiting") or {}
            if waiting.get("reason") in FAILED:
                why = f"{cs.get('image')}: {waiting.get('message') or waiting.get('reason')}"
                raise (PullError if waiting["reason"] in PULL_FAILED else PodmanError)(why)
            terminated = (cs.get("state") or {}).get("terminated")
            if terminated:
                raise PodmanError(f"the container {cs.get('name')} stopped: {terminated.get('reason')}")
        if st.get("phase") in ("Failed", "Succeeded"):
            raise PodmanError(f"the pod stopped: {st.get('reason') or st.get('phase')} {st.get('message') or ''}")
        if statuses and all((cs.get("state") or {}).get("running") for cs in statuses):
            for cs in statuses:
                if "@" in (cs.get("imageID") or ""):
                    digests[cs.get("image", "")] = cs["imageID"].split("@", 1)[1]
            return
        if time.monotonic() > deadline:
            reasons = {(cs.get("state") or {}).get("waiting", {}).get("reason") for cs in statuses} - {None}
            why = ", ".join(sorted(reasons)) or st.get("phase") or "no status"
            raise PodmanError(f"the pod didn't start within {int(timeout)} seconds ({why})")
        time.sleep(0.5)


def delete(*names: str, grace: int | None = None) -> None:
    """Deletes the pods and their pull secrets and returns once they're gone: one being deleted still holds its name,
    and steps of one job reuse names (a sync's tag listing, a Library sync's steps). Kubernetes would remove the
    secrets with their pods, but later."""
    if names:
        period = [] if grace is None else [f"--grace-period={grace}"]
        objects = [f"pod/{n}" for n in names] + [f"secret/{pull_secret(n)}" for n in names]
        subprocess.run(_kubectl("delete", *objects, "--ignore-not-found", "--wait=true", *period), capture_output=True)


def exec_args(pod: str, container: str, command: Sequence[str], stdin: bool = False) -> list[str]:
    return _kubectl("exec", *(["-i"] if stdin else []), pod, "-c", container, "--", *command)


def upload(pod: str, container: str, source: Path, target: str) -> None:
    """The content of the worker's directory source into target in the container."""
    proc = subprocess.Popen(
        exec_args(pod, container, python(UNTAR, target), stdin=True),
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    stdin = cast(IO[bytes], proc.stdin)
    try:
        with tarfile.open(fileobj=stdin, mode="w|") as tar:
            for entry in sorted(source.iterdir()):
                tar.add(entry, arcname=entry.name)
    except BrokenPipeError:
        pass
    finally:
        stdin.close()
    err = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
    if proc.wait() != 0:
        raise PodmanError(f"copying {source.name} into the pod failed: {err.strip()[-500:]}")


def download(pod: str, container: str, source: str, target: Path) -> None:
    """The content of source in the container into the worker's directory target, refusing links out of it,
    absolute paths and device files (the container's files are untrusted)."""
    proc = subprocess.Popen(
        exec_args(pod, container, python(TAR, source)), stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            tar.extractall(target, filter="data")
    except tarfile.TarError as e:
        proc.kill()
        proc.wait()
        raise PodmanError(f"copying {source} from the pod failed: {e}") from None
    err = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
    if proc.wait() != 0:
        raise PodmanError(f"copying {source} from the pod failed: {err.strip()[-500:]}")


def write_env(pod: str, container: str, env: Sequence[tuple[str, str | None]], values: dict[str, str]) -> None:
    """The secret variables (a value of None: from values, else the worker's own) as a file the command reads, not
    in the pod's definition."""
    lines = "".join(f"{k}={shlex.quote(values.get(k, os.environ.get(k, '')))}\n" for k, v in env if v is None)
    write = "import sys; open(sys.argv[1], 'w').write(sys.stdin.read())"
    r = subprocess.run(
        exec_args(pod, container, python(write, f"{ENV_DIR}/env"), stdin=True),
        input=lines,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise PodmanError(f"passing the variables into the pod failed: {(r.stderr or r.stdout).strip()[-500:]}")


def command(c: Container) -> list[str]:
    """c's command, in its working directory and with its secret variables if it has any. The working directory
    isn't the pod's: Kubernetes would create it before the worker's files are in, owned by root."""
    steps = []
    if any(v is None for _, v in c.env):
        steps.append(f"set -a; . {ENV_DIR}/env; set +a")
    if c.workdir:
        steps.append('cd "$0"')
    if not steps:
        return list(c.command)
    return ["sh", "-c", " && ".join(steps) + ' && exec "$@"', c.workdir or "sh", *c.command]


class Mirror:
    """Copies the files under paths in the container to the worker's directories while the container writes them:
    paths maps each container directory to the worker's."""

    def __init__(self, pod: str, container: str, paths: dict[str, Path]) -> None:
        self.paths = paths
        self.proc = subprocess.Popen(
            exec_args(pod, container, python(MIRROR, *paths)),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.thread = threading.Thread(target=self._copy, daemon=True)
        self.thread.start()

    def local(self, path: str) -> Path | None:
        for top, dest in self.paths.items():
            if path == top or path.startswith(top.rstrip("/") + "/"):
                rel = os.path.relpath(path, top)
                target = (dest / rel).resolve()
                if target.is_relative_to(dest.resolve()):
                    return target
        return None

    def _copy(self) -> None:
        for line in cast(IO[str], self.proc.stdout):
            try:
                item = json.loads(line)
                target = self.local(str(item["p"]))
                if target is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(f".{target.name}.{secrets.token_hex(4)}")
                tmp.write_bytes(base64.b64decode(item["d"]))
                os.replace(tmp, target)
            except ValueError, KeyError, OSError:
                continue

    def stop(self) -> None:
        self.proc.kill()
        self.proc.wait()
        self.thread.join(timeout=5)


class Started:
    """A command running in a pod, as subprocess.Popen for the callers: poll(), wait(), kill(), returncode, stdout.
    When it has ended, the worker's writable directories get the container's content and the pod is removed."""

    def __init__(
        self,
        pod: str,
        member: str,
        c: Container,
        proc: subprocess.Popen,
        mirror: Mirror | None,
        after: Callable[[], None] | None = None,
    ) -> None:
        self.pod, self.member, self.container, self.proc, self.mirror = pod, member, c, proc, mirror
        self.after = after  # instead of removing the pod (a job's pod, with the broker beside)
        self.stdout: IO | None = proc.stdout
        self.done = False

    @property
    def returncode(self) -> int | None:
        return self.proc.returncode if self.done else None

    def _finish(self) -> None:
        if self.done:
            return
        if self.mirror is not None:
            self.mirror.stop()
        try:
            fetch(self.pod, self.member, self.container)
        except PodmanError:
            pass  # the pod is gone (stopped, timed out): what the mirror copied is all there is
        if self.after is not None:
            self.after()
        else:
            delete(self.pod)
        self.done = True

    def poll(self) -> int | None:
        if self.proc.poll() is None:
            return None
        self._finish()
        return self.proc.returncode

    def wait(self, timeout: float | None = None) -> int:
        self.proc.wait(timeout)
        self._finish()
        return self.proc.returncode

    def kill(self) -> None:
        self.proc.kill()
        delete(self.pod)


def fill(pod: str, member: str, c: Container, secrets: dict[str, str] | None = None) -> None:
    """The worker's directories into the container, and the secret variables."""
    for m in c.mounts:
        if claimed(m) is None and _filled(m):
            upload(pod, member, m.source, m.target)
    if any(v is None for _, v in c.env):
        write_env(pod, member, c.env, secrets or {})


def fetch(pod: str, member: str, c: Container) -> None:
    """The container's writable directories back into the worker's."""
    for m in c.mounts:
        if not m.read_only and claimed(m) is None:
            download(pod, member, m.target, m.source)


def start(c: Container, stream: bool, timeout: float, follow: dict[str, Path] | None = None) -> Started:
    """c's command in a pod of its own; follow: container directories mirrored to the worker's while it runs."""
    name = pod_name(c.name)
    create(name, [("main", c)])
    try:
        wait_ready(name, timeout)
        fill(name, "main", c)
        mirror = Mirror(name, "main", follow) if follow else None
        proc = subprocess.Popen(
            exec_args(name, "main", command(c)),
            stdout=subprocess.PIPE if stream else subprocess.DEVNULL,
            stderr=subprocess.STDOUT if stream else subprocess.DEVNULL,
            text=stream,
        )
    except BaseException:
        delete(name)
        raise
    return Started(name, "main", c, proc, mirror)


@contextlib.contextmanager
def session(c: Container, timeout: float, secrets: dict[str, str] | None = None) -> Iterator[list[str]]:
    """A pod for c while the block runs, which gets the command to run c's command in it (the caller adds stdin and
    reads stdout as with podman run). The writable directories come back and the pod goes when the block ends."""
    name = pod_name(c.name)
    create(name, [("main", c)])
    try:
        wait_ready(name, timeout)
        fill(name, "main", c, secrets)
        yield exec_args(name, "main", command(c), stdin=c.stdin)
        with contextlib.suppress(PodmanError):
            fetch(name, "main", c)
    finally:
        delete(name)


class JobPod:
    """A playbook job's pod: the connection broker and the execution environment, sharing the pod's network and the
    broker's directory of SSH masters (read-only in the EE). Named as the EE's container, so stopping that (timeout,
    cancel) and removing it remove the pod. The steps before the playbook run in the EE's container too (session).
    Each of the worker's directories goes in once, when a command first needs it. The broker's status, certificate
    requests and connection log reach the worker's directories as the broker writes them; certificates the worker
    signs go back with put()."""

    BROKER, EE = "broker", "ee"

    def __init__(self, broker: Container, ee: Container, timeout: float) -> None:
        self.broker, self.ee = broker, ee
        self.name = pod_name(ee.name)
        self.mirrors: list[Mirror] = []
        self.broker_proc: subprocess.Popen | None = None
        self.placed: set[Path] = set()  # in the pod already, or the pod's own (mirrored to the worker's)
        create(self.name, [(self.BROKER, broker), (self.EE, ee)])
        try:
            wait_ready(self.name, timeout)
        except BaseException:
            delete(self.name)
            raise

    def _place(self, member: str, c: Container) -> None:
        for m in c.mounts:
            if m.source not in self.placed:
                self.placed.add(m.source)
                if claimed(m) is None and _filled(m):
                    upload(self.name, member, m.source, m.target)

    @contextlib.contextmanager
    def session(self, c: Container) -> Iterator[list[str]]:
        """The command that runs c in the EE's container, for the steps before the playbook (in the pod's network).
        c has the EE's image and reads some of its directories, at the same places; no secret variables, which would
        stay where the playbook runs."""
        ee = {(m.source, m.target) for m in self.ee.mounts}
        if (
            c.image != self.ee.image
            or any(v is None for _, v in c.env)
            or any(not m.read_only or (m.source, m.target) not in ee for m in c.mounts)
        ):
            raise ValueError(f"{' '.join(c.command[:2])} can't run in the job's pod")
        self._place(self.EE, c)
        yield exec_args(self.name, self.EE, command(c), stdin=c.stdin)

    def start_broker(self, follow: dict[str, Path]) -> None:
        """The broker's own command; follow: its directories mirrored to the worker's."""
        self.placed.update(follow.values())
        self._place(self.BROKER, self.broker)
        self.mirrors.append(Mirror(self.name, self.BROKER, follow))
        self.broker_proc = subprocess.Popen(
            exec_args(self.name, self.BROKER, command(self.broker)),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )

    def broker_running(self) -> bool:
        return self.broker_proc is not None and self.broker_proc.poll() is None

    def broker_log(self) -> str:
        if self.broker_proc is None or self.broker_running() or self.broker_proc.stderr is None:
            return ""
        return self.broker_proc.stderr.read()

    def put(self, local: Path, target: str) -> None:
        """One file of the worker's into the broker's container (a signed certificate), complete or not at all."""
        write = (
            "import os, sys\n"
            "tmp = sys.argv[1] + '.part'\n"
            "open(tmp, 'wb').write(sys.stdin.buffer.read())\n"
            "os.chmod(tmp, 0o600)\n"
            "os.replace(tmp, sys.argv[1])\n"
        )
        r = subprocess.run(
            exec_args(self.name, self.BROKER, python(write, target), stdin=True),
            input=local.read_bytes(),
            capture_output=True,
        )
        if r.returncode != 0:
            raise PodmanError(f"copying {local.name} into the pod failed: {r.stderr.decode(errors='replace')[-500:]}")

    def start_ee(self, stream: bool) -> subprocess.Popen:
        """The EE's command, as a process for the caller (Started)."""
        self._place(self.EE, self.ee)
        mirror = Mirror(self.name, self.EE, _follow_paths(self.ee)) if self.ee.follow else None
        proc = subprocess.Popen(
            exec_args(self.name, self.EE, command(self.ee)),
            stdout=subprocess.PIPE if stream else subprocess.DEVNULL,
            stderr=subprocess.STDOUT if stream else subprocess.DEVNULL,
            text=stream,
        )
        return cast(subprocess.Popen, Started(self.name, self.EE, self.ee, proc, mirror, after=self.close))

    def close(self) -> None:
        for m in self.mirrors:
            m.stop()
        self.mirrors = []
        if self.broker_proc is not None and self.broker_proc.poll() is None:
            self.broker_proc.kill()
        delete(self.name)


def _follow_paths(c: Container) -> dict[str, Path]:
    from .containers import _follow

    return _follow(c)
