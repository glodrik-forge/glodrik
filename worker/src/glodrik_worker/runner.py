# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run a job: work out its scope, start its broker, run the EE, clean up.

Each job runs two rootless containers:

- broker (UID 65532, Hummingbird's container user): holds the SSH
  credentials of the hosts in scope and the job's gateway certificate, and
  keeps one master connection per host.
- EE (UID 1000 in AAP EEs): runs ansible-runner. No SSH credentials. It
  reuses the broker's masters through the shared directory, mounted
  read-only, and joins the broker's network namespace.

An OpenSSH master only serves clients with its own kernel UID. Each container
gets its own user namespace (--userns=keep-id) that maps its user to the same
host user, so the UIDs match although they differ inside the containers. A
podman pod can't do this, because all its containers share one user
namespace. Both share one SELinux level so the EE can reach the sockets.
They share nothing else: not the PID namespace, so the EE can't see or trace
the broker's processes, and not their file systems.
"""

from __future__ import annotations

import json
import logging
import os
import random
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import archives, containers, gatecheck, hostcheck, projects, telemetry
from . import facts as facts_mod
from . import images as images_mod
from . import requirements as requirements_mod
from . import scope as scope_mod
from . import upload as upload_mod
from . import vault as vault_mod
from .containers import Container, Mount
from .issuer import CertificateIssuer, issuer_from_env, new_key_pair
from .jobdir import (
    BROKER_ROOT,
    EE_ROOT,
    SHARED_ROOT,
    content_paths,
    gateway_destinations,
    gateways_in_use,
    render_broker,
    render_ee,
    vault_args,
)
from .mask import Masker
from .spec import InventorySyncSpec, JobSpec, SyncSpec

log = logging.getLogger("glodrik.worker")

EE_UID = int(os.environ.get("GLODRIK_EE_UID", "1000"))
# A commit's archive from the API, into the path; False: the API has none (fetch_commit).
Archive = Callable[[str, str, Path], bool]
BROKER_UID = 65532
BROKER_READY_TIMEOUT = 120


def broker_image() -> str:
    return os.environ.get("GLODRIK_BROKER_IMAGE", "localhost/glodrik-broker:latest")


def job_root() -> Path:
    if root := os.environ.get("GLODRIK_JOB_ROOT"):
        return Path(root)
    # /run/user/<uid> is a tmpfs, so secrets never reach disk.
    return Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "glodrik" / "jobs"  # noqa: S108


@dataclass
class JobResult:
    rc: int
    status: str
    events: list[dict]
    ee_digest: str | None
    scope: list[str]
    broker_status: dict
    error: str | None = None  # e.g. the timeout
    warnings: list[str] = field(default_factory=list)  # e.g. LFS files that stayed pointer files
    facts: dict[str, dict] = field(default_factory=dict)  # the fact cache's: what the playbook gathered or changed


def lfs_warning(missing: list[str], shown: int = 10) -> str:
    """For the job: which LFS files it got as pointer files (removed on the server, or never fetched)."""
    names = ", ".join(missing[:shown]) + (f" and {len(missing) - shown} more" if len(missing) > shown else "")
    many = len(missing) != 1
    return (
        f"{len(missing)} LFS file{'s' if many else ''} {'aren' if many else 'isn'}'t on the worker and "
        f"stay{'' if many else 's a'} pointer file{'s' if many else ''}: {names}"
    )


class Stopper:
    """Stops a job's container when it runs past its timeout or is canceled (canceled() is asked at most
    once a second), and again every 15 s while it hasn't stopped. reason: None, "timeout" or "canceled"."""

    CHECK_SECONDS, RETRY_SECONDS = 1.0, 15.0

    def __init__(
        self,
        container: str,
        timeout: int | None,
        canceled: Callable[[], bool] | None = None,
        grace: int = 10,
        started: float | None = None,
    ) -> None:
        self.container, self.timeout, self.canceled, self.grace = container, timeout, canceled, grace
        self.started = time.monotonic() if started is None else started
        self.reason: str | None = None
        self.last_check = self.last_stop = float("-inf")

    def asked(self) -> bool:
        """Whether a cancel was requested; errors (Valkey away) count as no."""
        if self.canceled is None:
            return False
        try:
            return bool(self.canceled())
        except Exception as e:  # noqa: BLE001 - checked again in a second
            log.warning("couldn't check for a cancel: %s", e)
            return False

    def overdue(self) -> bool:
        return bool(self.timeout) and time.monotonic() - self.started > (self.timeout or 0)

    def check(self) -> None:
        now = time.monotonic()
        if self.reason is None:
            if self.overdue():
                self.reason = "timeout"
            elif now - self.last_check >= self.CHECK_SECONDS:
                self.last_check = now
                if self.asked():
                    self.reason = "canceled"
        if self.reason is not None and now - self.last_stop >= self.RETRY_SECONDS:
            self.last_stop = now
            log.info("%s: stopping (%s)", self.container, self.reason)
            containers.stop(self.container, self.grace)

    def error(self, timeout: int | None) -> str | None:
        return f"timed out after {timeout} s" if self.reason == "timeout" else None

    def status(self, status: str, rc: int) -> tuple[str, int]:
        if self.reason == "timeout":
            return "failed", rc or 1
        if self.reason == "canceled":
            return "canceled", rc or 1
        return status, rc


class GatewayDown(RuntimeError):
    """A gateway the job's hosts use can't be reached from this worker: the job doesn't start."""


def _label() -> str:
    a, b = sorted(random.sample(range(1024), 2))
    return f"label=level:s0:c{a},c{b}"


def _in_ee(spec: JobSpec, eedir: Path, stdin: bool = False, command: tuple[str, ...] = ()) -> Container:
    """A run in the job's EE without network, with the project's installed collections and roles first on
    Ansible's paths, as the job itself has them. It only reads the EE directory."""
    paths = content_paths(eedir / "project", spec.roles_path, spec.collections_path)
    return Container(
        spec.ee_image,
        command,
        uid=EE_UID,
        pull=spec.ee_pull,
        registry=spec.ee_registry,
        stdin=stdin,
        network=containers.NO_NETWORK,
        mounts=(Mount(eedir, EE_ROOT, read_only=True),),
        workdir=f"{EE_ROOT}/project",
        env=tuple((k, paths[k]) for k in sorted(paths)),
    )


def list_hosts_cmd(spec: JobSpec, eedir: Path) -> Container:
    cmd = [
        "ansible-playbook",
        "--list-hosts",
        "-i",
        f"{EE_ROOT}/inventory/hosts.json",
        "-e",
        f"@{EE_ROOT}/env/extravars",
        *vault_args(spec.vaults),
    ]
    if spec.limit:
        cmd += ["--limit", spec.limit]
    return _in_ee(spec, eedir, command=(*cmd, spec.playbook))


def delegates_cmd(spec: JobSpec, eedir: Path) -> Container | None:
    """`ansible --list-hosts` for the template's delegate patterns (without the limit), if any needs it."""
    pattern = scope_mod.delegate_pattern(spec)
    if pattern is None:
        return None
    return _in_ee(
        spec, eedir, command=("ansible", "-i", f"{EE_ROOT}/inventory/hosts.json", "--list-hosts", "--", pattern)
    )


class EventFollower:
    """Picks up ansible-runner's event files as they appear.

    Files are named <counter>-<uuid>.json; "-partial" files are still being
    written. A file that doesn't parse yet is retried on the next poll.
    """

    def __init__(self, events_dir: Path, on_event: Callable[[dict], None] | None, masker: Masker | None = None) -> None:
        self.dir, self.on_event = events_dir, on_event
        self.masker = masker or Masker([])
        self.seen: set[str] = set()
        self.events: list[dict] = []
        self.said = 0

    def say(self, text: str) -> None:
        """Output of Glodrik's own, before the playbook's: its events are counted on from there."""
        self.said += 1
        self._pass_on({"counter": self.said, "event": "verbose", "stdout": text})

    def _pass_on(self, ev: dict) -> None:
        ev = self.masker.event(ev)
        self.events.append(ev)
        if self.on_event:
            self.on_event(ev)

    def poll(self) -> None:
        if not self.dir.is_dir():
            return

        def counter(p: Path) -> int:
            head = p.name.split("-", 1)[0]
            return int(head) if head.isdigit() else 0

        for path in sorted(self.dir.glob("*.json"), key=counter):
            if path.name in self.seen or path.name.endswith("-partial.json"):
                continue
            try:
                ev = json.loads(path.read_text())
            except OSError, ValueError:
                continue
            self.seen.add(path.name)
            if self.said:
                ev["counter"] = int(ev.get("counter") or 0) + self.said
            self._pass_on(ev)


def _copy_masked(src, dst, masker: Masker) -> None:
    for line in src:
        dst.write(masker.text(line))
        dst.flush()


class Certifier:
    """Answers the broker's requests for certificates of hosts added at run time behind a gateway: each
    certreq/<n>.json ({"host", "destination"}) gets runtime/<n>-cert.pub for the job's gateway key, signed for
    that one destination, or certreq/<n>.error saying why not."""

    def __init__(
        self,
        brokerdir: Path,
        job_id: str,
        issuer: Callable[[], CertificateIssuer],
        push: Callable[[Path, str], None] | None = None,
    ) -> None:
        self.brokerdir, self.job_id, self.issuer = brokerdir, job_id, issuer
        self.push = push  # in a pod: each answer into the broker's directory there (kube.JobPod.put)
        self.done: set[str] = set()

    def poll(self) -> None:
        requests = self.brokerdir / "certreq"
        for req in sorted(requests.glob("[0-9]*.json")):
            n = req.stem
            if n in self.done:
                continue
            self.done.add(n)
            try:
                ask = json.loads(req.read_text())
                self.sign(n, str(ask["host"]), str(ask["destination"]))
            except Exception as e:  # noqa: BLE001 - the broker reports it as the host's failure
                tmp = requests / f".{n}.error"
                tmp.write_text(f"no gateway certificate for it: {e}"[:500])
                os.replace(tmp, requests / f"{n}.error")
                if self.push is not None:
                    self.push(requests / f"{n}.error", f"{BROKER_ROOT}/certreq/{n}.error")

    def sign(self, n: str, host: str, destination: str) -> None:
        work = self.brokerdir / "certwork"
        work.mkdir(mode=0o700, exist_ok=True)
        pub = work / f"{n}.pub"
        shutil.copyfile(self.brokerdir / "ssh" / "gateway.pub", pub)
        cert = self.issuer().sign(pub, self.job_id, [destination], runtime_host=host)
        cert.chmod(0o600)
        os.replace(cert, self.brokerdir / "ssh" / "runtime" / f"{n}-cert.pub")
        if self.push is not None:
            self.push(self.brokerdir / "ssh" / "runtime" / f"{n}-cert.pub", f"{BROKER_ROOT}/ssh/runtime/{n}-cert.pub")
        pub.unlink(missing_ok=True)


def wait_for_broker(running: Callable[[], bool], logs: Callable[[], str], shared: Path) -> dict:
    """The broker's status once it's ready; RuntimeError with its log if it exits first."""
    deadline = time.monotonic() + BROKER_READY_TIMEOUT
    status: dict = {}
    while time.monotonic() < deadline:
        try:
            status = json.loads((shared / "status.json").read_text())
        except OSError, ValueError:
            status = {}
        if status.get("ready"):
            return status
        if not running():
            raise RuntimeError(f"broker exited:\n{logs()[-4000:]}")
        time.sleep(0.2)
    raise RuntimeError(f"broker not ready after {BROKER_READY_TIMEOUT}s: {status}")


def fetch_commit(
    spec: JobSpec | InventorySyncSpec,
    dest: Path,
    on_copy: Callable[..., None] | None,
    warnings: list[str],
    on_step: images_mod.OnStep | None = None,
    archive: Archive | None = None,
) -> None:
    """Extracts the job's commit into dest (the content commit if there is one: the synced commit plus
    installed collections and roles). If this worker lacks it, it gets it from the API: archive(project_id,
    revision, path) downloads it (archives.py). If the API has none, it copies the clone from the sync's worker
    first (the job waits), reported to on_copy(project_id, source, status, started, error)."""
    project_id, revision = spec.project_id, spec.project_content_revision or spec.project_revision
    if project_id is None or revision is None:
        raise projects.ProjectError("the job names no commit of a git project")

    def download() -> bool:
        if archive is None:
            return False
        if on_step:
            on_step("Downloading the project")
        tarball = dest.with_name(dest.name + ".tar.gz")
        try:
            if not archive(project_id, revision, tarball):
                return False
            archives.unpack(tarball, dest)
            return True
        finally:
            tarball.unlink(missing_ok=True)

    def extract() -> list[str]:
        return projects.extract(
            project_id,
            revision,
            dest,
            EE_UID,
            spec.project_submodules,
            spec.project_lfs,
        )

    try:
        missing = extract()
    except projects.MissingCommit:
        if download():
            return
        if not spec.project_source or spec.project_source == projects.own_source():
            raise
        log.info("job %s: copying project %s from %s", spec.job_id, spec.project_id, spec.project_source)
        if on_step:
            on_step("Copying the project from the worker that synced it")
        started_copy = datetime.now(UTC)
        try:
            projects.pull(project_id, spec.project_source)
        except projects.ProjectError as e:
            if on_copy:
                status = "missing" if isinstance(e, projects.SourceMissing) else "failed"
                on_copy(spec.project_id, spec.project_source, status, started_copy, str(e))
            raise
        if on_copy:
            on_copy(spec.project_id, spec.project_source, "ok", started_copy)
        missing = extract()
    if missing:
        log.warning("job %s: %d LFS files aren't on this worker; they stay pointer files", spec.job_id, len(missing))
        warnings.append(lfs_warning(missing))


def run_sync(
    spec: SyncSpec,
    keep_jobdir: bool = False,
    stream=None,
    on_event: Callable[[dict], None] | None = None,
    canceled: Callable[[], bool] | None = None,
    on_step: images_mod.OnStep | None = None,
) -> projects.SyncResult:
    """A project sync: no broker, the management EE with network and the project's clone."""
    root = job_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    jobdir = root / spec.job_id
    jobdir.mkdir(mode=0o700)
    try:
        images_mod.own(projects.management_ee(), EE_UID, jobdir, on_step)
        return projects.run_sync(spec, jobdir, EE_UID, stream=stream, on_event=on_event, canceled=canceled)
    finally:
        containers.remove(f"glodrik-job-{spec.job_id}-sync")
        if not keep_jobdir:
            shutil.rmtree(jobdir, ignore_errors=True)


def run_library(
    spec,
    api,
    keep_jobdir: bool = False,
    stream=None,
    on_event: Callable[[dict], None] | None = None,
    canceled: Callable[[], bool] | None = None,
    threads: int = 1,
    on_step: images_mod.OnStep | None = None,
):
    """The Library's import or sync (library.py): no broker, the management EE; threads versions at once."""
    from . import library

    root = job_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    jobdir = root / spec.job_id
    jobdir.mkdir(mode=0o700)
    try:
        images_mod.own(projects.management_ee(), EE_UID, jobdir, on_step)
        return library.run(
            spec, jobdir, EE_UID, api, stream=stream, on_event=on_event, canceled=canceled, threads=threads
        )
    finally:
        if not keep_jobdir:
            shutil.rmtree(jobdir, ignore_errors=True)


def run_inventory_sync(
    spec: InventorySyncSpec,
    keep_jobdir: bool = False,
    stream=None,
    on_event: Callable[[dict], None] | None = None,
    on_copy: Callable[..., None] | None = None,
    canceled: Callable[[], bool] | None = None,
    on_step: images_mod.OnStep | None = None,
    archive: Archive | None = None,
):
    """An inventory source's sync (inventory.py): no broker, the source's EE with network and the
    project's commit. Returns an inventory.InventorySyncResult, with LFS warnings of the extraction."""
    from . import inventory

    root = job_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    jobdir = root / spec.job_id
    jobdir.mkdir(mode=0o700)
    warnings: list[str] = []
    try:
        if spec.project_id is not None or not spec.ee_image:  # the management EE reads the project's commit too
            images_mod.own(projects.management_ee(), EE_UID, jobdir, on_step)
        if spec.ee_image:
            images_mod.ensure(spec.ee_image, spec.ee_pull, spec.ee_registry, jobdir, on_step)
            images_mod.prepare(spec.ee_image, EE_UID, on_step)
        result = inventory.run(
            spec,
            jobdir,
            EE_UID,
            lambda dest: fetch_commit(spec, dest, on_copy, warnings, on_step, archive),
            stream=stream,
            on_event=on_event,
            canceled=canceled,
        )
        result.warnings = warnings + result.warnings
        return result
    finally:
        containers.remove(f"glodrik-job-{spec.job_id}-inventory")
        if not keep_jobdir:
            shutil.rmtree(jobdir, ignore_errors=True)


def run(
    spec: JobSpec,
    keep_jobdir: bool = False,
    stream=None,
    issuer: CertificateIssuer | None = None,
    on_event: Callable[[dict], None] | None = None,
    on_copy: Callable[..., None] | None = None,
    canceled: Callable[[], bool] | None = None,
    on_scope: Callable[[list[str]], None] | None = None,
    fetch_upload: Callable[[], bytes] | None = None,
    on_step: images_mod.OnStep | None = None,
    archive: Archive | None = None,
) -> JobResult:
    """Run the job. on_event gets each ansible-runner event while the job runs; on_copy(project_id, source,
    status, started, error) hears about a copy of the project made because the commit was missing;
    archive: downloads the commit if this worker lacks it (fetch_commit);
    on_scope gets the hosts in scope once they're known, before the playbook starts; on_step hears what the job
    does until then (pulling the image, reading the project);
    canceled() says whether the job was canceled meanwhile (the EE is stopped then, status "canceled").

    Events, stream output and error messages are masked (mask.py)."""
    started = time.monotonic()  # the timeout counts from here, as the API's (from the job's start)
    root = job_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    jobdir = root / spec.job_id
    jobdir.mkdir(mode=0o700)
    eedir, brokerdir, shared = jobdir / "ee", jobdir / "broker", jobdir / "shared"
    broker = f"glodrik-job-{spec.job_id}-broker"
    ee = f"glodrik-job-{spec.job_id}-ee"
    label = _label()
    warnings: list[str] = []
    job_pod = None
    try:
        # The broker and the EE that runs the playbook in the broker's network namespace (with Kubernetes: one pod
        # for both, which also runs the steps before the playbook, kube.JobPod).
        broker_c = Container(
            broker_image(),
            ("python3", "-m", "glodrik_broker"),
            name=broker,
            uid=BROKER_UID,
            run_as=True,
            detach=True,
            own_image=True,
            label=label,
            mounts=(Mount(brokerdir, BROKER_ROOT), Mount(shared, SHARED_ROOT)),
        )
        ee_c = Container(
            spec.ee_image,
            (
                "ansible-runner",
                "run",
                EE_ROOT,
                "--ident",
                spec.job_id,
                "--playbook",
                spec.playbook,
                *(["--limit", spec.limit] if spec.limit else []),
            ),
            name=ee,
            uid=EE_UID,
            pull=spec.ee_pull,
            registry=spec.ee_registry,
            network=broker,
            label=label,
            mounts=(Mount(eedir, EE_ROOT), Mount(shared, SHARED_ROOT, read_only=True)),
            env=(("ANSIBLE_FORCE_COLOR", "0"),),
            follow=(f"{EE_ROOT}/artifacts",),  # with the fact cache's files (facts.py)
        )
        # 0. The images: the execution environment's as its pull policy says, and Glodrik's own (images.py).
        images_mod.ensure(spec.ee_image, spec.ee_pull, spec.ee_registry, jobdir, on_step)
        images_mod.prepare(spec.ee_image, EE_UID, on_step)
        images_mod.own(broker_image(), BROKER_UID, jobdir, on_step)
        if spec.project_id is not None:
            images_mod.own(projects.management_ee(), EE_UID, jobdir, on_step)
        session: containers.Session = containers.session
        if containers.kubernetes():  # the node pulls the images as the pod starts
            from . import kube

            if on_step:
                on_step("Starting the job's pod")
            job_pod = kube.JobPod(broker_c, ee_c, containers.pull_timeout())
            session = job_pod.session
        if on_step:
            on_step("Reading the project and the inventory")
        # 1. EE directory without credentials (secret survey answers are variables, masked in the output), then the
        # scope from the EE itself.
        fill = None
        if (sha256 := spec.upload_sha256) is not None:  # a test run's working copy (fetch_upload: from the API)

            def fill(dest: Path) -> None:
                if fetch_upload is None:
                    raise upload_mod.UploadError("no way to fetch the working copy")
                upload_mod.extract(fetch_upload(), dest, sha256)
                if on_step and requirements_mod.find(dest):
                    on_step("Installing the collections and roles in the requirements files")
                requirements_mod.install(spec, dest, canceled, started)
        elif spec.project_dir is None:

            def fill(dest: Path) -> None:
                fetch_commit(spec, dest, on_copy, warnings, on_step, archive)

        render_ee(spec, eedir, fill)
        # What the project's vaulted content decrypts to, masked like the credentials' secrets (vault.py).
        vaulted = vault_mod.scan(spec, eedir, _in_ee(spec, eedir, stdin=True), session)
        if spec.vaults and (unopened := vault_mod.unopened_warning(vaulted, "job's")):
            warnings.append(unopened)
        # The planned hosts (matched and declared) are recorded and opened at once; the others in scope
        # connect on demand (every inventory host, unless the template has strict scope).
        planned = scope_mod.compute(spec, list_hosts_cmd(spec, eedir), delegates_cmd(spec, eedir), warnings, session)
        in_scope = scope_mod.allowed(spec, planned)
        if on_scope:
            on_scope(sorted(planned))
        # No job through a gateway this worker can't reach (gatecheck.py): checked now, before the broker starts.
        if why := gatecheck.down([g for g in gateways_in_use(spec, in_scope) if g.gateway is None]):
            raise GatewayDown(why)

        if on_step:
            on_step("Starting the playbook")
        # 2. Broker directory with the credentials of hosts in scope, and the
        #    gateway certificate allowing exactly their addresses.
        gw_pub = render_broker(spec, brokerdir, in_scope, prewarm=planned, warnings=warnings)
        if gateways_in_use(spec, in_scope):
            new_key_pair(gw_pub.with_suffix(""))
            # Only the hosts in scope and the gateways chained behind others; a gateway only hosts added at
            # run time use needs none here, they get certificates of their own (Certifier).
            if destinations := gateway_destinations(spec, in_scope):
                cert = (issuer or issuer_from_env()).sign(gw_pub, spec.job_id, destinations)
                cert.chmod(0o600)
        certifier = Certifier(brokerdir, spec.job_id, lambda: issuer or issuer_from_env())
        connections = telemetry.ConnectionLog(brokerdir / "log" / "connections.jsonl")  # the broker's, as figures
        shared.mkdir(mode=0o700)

        # 3. Broker, then the EE in the broker's network namespace.
        if job_pod is not None:
            job_pod.start_broker(
                {
                    SHARED_ROOT: shared,
                    f"{BROKER_ROOT}/certreq": brokerdir / "certreq",
                    f"{BROKER_ROOT}/log": brokerdir / "log",
                }
            )
            certifier.push = job_pod.put
            broker_status = wait_for_broker(job_pod.broker_running, job_pod.broker_log, shared)
        else:
            containers.run(containers.run_args(broker_c), "starting the connection broker")
            broker_status = wait_for_broker(lambda: containers.running(broker), lambda: containers.logs(broker), shared)

        masker = Masker(spec.secrets() + vaulted.values, spec.mask_patterns)
        follower = EventFollower(eedir / "artifacts" / spec.job_id / "job_events", on_event, masker)
        stopper = Stopper(ee, spec.timeout, canceled, started=started)
        if spec.upload_sha256 is not None and (hosts := {h for h in planned if hostcheck.connects(spec, h)}):
            if on_step:
                on_step("Connecting to the hosts")
            failed = hostcheck.refused(spec, hosts)
            failed |= hostcheck.wait(shared, hosts - failed.keys(), lambda: stopper.asked() or stopper.overdue())
            if failed:
                follower.say(hostcheck.message(spec, failed, len(hosts)))
            if on_step:
                on_step("Starting the playbook")
        if stopper.asked():  # canceled while the project was extracted or the broker started
            return JobResult(
                rc=1,
                status="canceled",
                events=[],
                ee_digest=None,
                scope=sorted(planned),
                broker_status=broker_status,
                warnings=warnings,
            )
        if job_pod is not None:
            proc = job_pod.start_ee(stream is not None)
        else:
            proc = containers.start(ee_c, jobdir, stream)
        copier = None
        if stream is not None:
            copier = threading.Thread(target=_copy_masked, args=(proc.stdout, stream, masker), daemon=True)
            copier.start()
        while proc.poll() is None:
            follower.poll()
            stopper.check()
            certifier.poll()
            connections.poll()
            time.sleep(0.25)
        follower.poll()
        connections.poll()
        if copier is not None:
            copier.join(timeout=5)

        artifacts = eedir / "artifacts" / spec.job_id
        status_file, rc_file = artifacts / "status", artifacts / "rc"
        status = status_file.read_text().strip() if status_file.exists() else "error"
        rc = int(rc_file.read_text().strip()) if rc_file.exists() else proc.returncode or 1
        status, rc = stopper.status(status, rc)
        gathered = {}
        if spec.fact_cache is not None:
            gathered = facts_mod.read(eedir, spec.job_id, spec.fact_cache, set(spec.hosts), masker.value)
        try:  # the connections as they ended up, opened at once or on demand
            broker_status = json.loads((shared / "status.json").read_text())
        except OSError, ValueError:
            pass
        return JobResult(
            rc=rc,
            status=status,
            events=follower.events,
            ee_digest=images_mod.digest(spec.ee_image),
            scope=sorted(planned),
            broker_status=broker_status,
            error=stopper.error(spec.timeout)
            or (None if status_file.exists() else containers.failure(jobdir, proc.returncode, masker)),
            warnings=warnings,
            facts=gathered,
        )
    finally:
        if job_pod is not None:
            job_pod.close()
        containers.remove(ee, broker)
        if not keep_jobdir:
            shutil.rmtree(jobdir, ignore_errors=True)
