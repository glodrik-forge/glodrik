# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Worker loop: take jobs from the queue, run them, stream their events.

    python -m glodrik_worker serve

For each job:
1. POST /api/internal/jobs/{id}/start; the API refuses unless the job is pending.
2. GET  /api/internal/jobs/{id}/spec; the job spec v1 with credentials.
3. Run it (runner.run). Each ansible-runner event, masked (mask.py), goes to the Valkey event
   stream as soon as it exists; the API stores them.
4. POST /api/internal/jobs/{id}/finish with status, rc, scope and how many
   events were sent.
5. Acknowledge the queue entry.

Library jobs (the entry's kind: library_import, library_sync) run beside the others, up to
GLODRIK_WORKER_LIBRARY_JOBS at a time, each importing GLODRIK_WORKER_LIBRARY_THREADS versions at once; the other
jobs run one after another, as before. Entries left from before a restart run one after another too.

Settings: GLODRIK_API_URL, GLODRIK_WORKER_TOKEN, GLODRIK_VALKEY_URL,
GLODRIK_VALKEY_PREFIX (default "glodrik"), GLODRIK_WORKER_NAME (default the
hostname; set it for several workers on one machine), GLODRIK_WORKER_JOBS
("all", "syncs" or "playbooks", default "all"), GLODRIK_WORKER_LIBRARY_JOBS and GLODRIK_WORKER_LIBRARY_THREADS
(library_capacity; an admin may choose them in the UI, the environment wins), plus the runner's container
settings and, for git projects,
GLODRIK_MANAGEMENT_EE, GLODRIK_PROJECT_CACHE, GLODRIK_PROJECT_SOURCE,
GLODRIK_PROJECT_SSH_KEY and GLODRIK_PROJECT_PULL_TIMEOUT (projects.py). Gateway
certificates come from the API; GLODRIK_DEV_CA is only for `run`.

The worker registers with the API and keeps a heartbeat (Heartbeat); the API
assigns jobs to it on <prefix>:worker:<name> (docs: design/workers.md). A
worker taking only playbooks copies the sync worker's clones (Copier): all of
them at start, on resync and when self-healing, and each project right after
its sync (<prefix>:synced).

A worker that runs playbooks also works out variable previews (Previewer, preview.py), from its own queue
<prefix>:previews:<name>, beside its jobs.

A worker that runs playbooks reports the images it has with its heartbeat, and the API may give it execution
environments to inspect in its answer (Inspector, images.py; docs: design/execution-environments.md).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

import valkey

from . import containers, gatecheck, images, metricpoints, preview, projects, runner, telemetry
from .mask import Masker
from .spec import InventorySyncSpec, JobSpec, LibraryImportSpec, LibrarySyncSpec, Registry, SyncSpec, parse_any

log = logging.getLogger("glodrik.worker")

JOB_GROUP = "workers"
STATUS = {"successful": "successful", "failed": "failed", "canceled": "canceled"}


class ApiError(RuntimeError):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"the backend answered {status}: {_detail(detail)}")
        self.status = status


def _detail(body: str) -> str:
    """FastAPI's {"detail": "..."} as its text, so a job's error reads as the API's reason."""
    try:
        detail = json.loads(body).get("detail")
    except ValueError, AttributeError:
        return body
    return detail if isinstance(detail, str) else body


@dataclass
class Api:
    url: str
    token: str

    def _call(self, method: str, path: str, body: dict | None = None, timeout: float = 30) -> Any:
        req = urllib.request.Request(  # noqa: S310
            f"{self.url.rstrip('/')}/api/internal{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers=telemetry.inject({"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}),
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode(errors="replace")[:2000]) from None

    def start(self, job_id: str, worker: str) -> bool:
        try:
            self._call("POST", f"/jobs/{job_id}/start", {"worker": worker})
            return True
        except ApiError as e:
            if e.status in (404, 409):
                return False
            raise

    def spec(self, job_id: str) -> dict:
        return self._call("GET", f"/jobs/{job_id}/spec")

    def upload(self, job_id: str) -> bytes:
        """A test run's working copy (tar.gz)."""
        req = urllib.request.Request(  # noqa: S310
            f"{self.url.rstrip('/')}/api/internal/jobs/{job_id}/upload",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310
                return r.read()
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode(errors="replace")[:2000]) from None

    def library_artifact(self, job_id: str, dest: Path) -> None:
        """The tarball a Library import checks, into dest."""
        req = urllib.request.Request(  # noqa: S310
            f"{self.url.rstrip('/')}/api/internal/jobs/{job_id}/library-artifact",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as r, dest.open("xb") as f:  # noqa: S310
                shutil.copyfileobj(r, f, 1024 * 1024)
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode(errors="replace")[:2000]) from None

    def put_library_artifact(self, job_id: str, sha256: str, path: Path) -> None:
        """A tarball a Library sync downloaded, for the API to keep."""
        with path.open("rb") as f:
            req = urllib.request.Request(  # noqa: S310
                f"{self.url.rstrip('/')}/api/internal/jobs/{job_id}/library-artifacts/{sha256}",
                method="PUT",
                data=f,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Content-Type": "application/gzip",
                    "Content-Length": str(path.stat().st_size),
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=600) as r:  # noqa: S310
                    r.read()
            except urllib.error.HTTPError as e:
                raise ApiError(e.code, e.read().decode(errors="replace")[:2000]) from None

    def library_versions(self, job_id: str, versions: list[dict]) -> None:
        """Versions a Library sync imported, after their tarballs, for the API to file right away."""
        self._call("POST", f"/jobs/{job_id}/library-versions", {"versions": versions}, timeout=300)

    def finish(self, job_id: str, **fields) -> None:
        # An inventory sync's result may be large, and the API applies it before answering.
        self._call("POST", f"/jobs/{job_id}/finish", fields, timeout=300)

    def scope(self, job_id: str, hosts: list[str]) -> None:
        self._call("PUT", f"/jobs/{job_id}/scope", {"hosts": hosts})

    def certificate(
        self, job_id: str, public_key: str, destinations: list[str], runtime_host: str | None = None
    ) -> str:
        return self._call(
            "POST",
            f"/jobs/{job_id}/certificate",
            {
                "public_key": public_key,
                "destinations": destinations,
                **({"runtime_host": runtime_host} if runtime_host else {}),
            },
        )["certificate"]

    def heartbeat(self, name: str, **fields) -> dict:
        return self._call("POST", f"/workers/{name}/heartbeat", fields)

    def ee_spec(self, ee_id: str) -> dict:
        """{ee_image, ee_pull, ee_registry}: how to pull an execution environment to inspect it."""
        return self._call("GET", f"/execution-environments/{ee_id}/spec")

    def inspection(self, ee_id: str, status: str, inspection: dict | None = None, error: str | None = None) -> None:
        self._call(
            "PUT",
            f"/execution-environments/{ee_id}/inspection",
            {"status": status, "inspection": inspection, "error": error[-10000:] if error else None},
        )

    def preview_spec(self, preview_id: str, worker: str) -> dict | None:
        """{"spec": a playbook job's spec, "host"}: a variable preview to work out, now running on worker; None if
        it isn't pending any more."""
        try:
            return self._call("POST", f"/variable-previews/{preview_id}/start", {"worker": worker})
        except ApiError as e:
            if e.status in (404, 409):
                return None
            raise

    def preview_finish(
        self, preview_id: str, status: str, result: dict | None = None, error: str | None = None
    ) -> None:
        self._call(
            "POST",
            f"/variable-previews/{preview_id}/finish",
            {"status": status, "result": result, "error": error[-10000:] if error else None},
            timeout=120,
        )

    def projects(self, name: str) -> list[dict]:
        """The projects to copy and where from: [{"project_id", "source"}]."""
        return self._call("GET", f"/workers/{name}/projects")

    def retention(self, name: str, project_id: str | None = None) -> dict:
        """{"prune", "retention_days", "projects": [{"project_id", "keep": [commit], "syncing"}]}: the git
        projects (or just project_id) and the commits to keep of each."""
        return self._call("GET", f"/workers/{name}/retention" + (f"?project={project_id}" if project_id else ""))

    def copy(
        self, name: str, project_id: str, status: str, source: str, started_at: datetime, error: str | None = None
    ) -> None:
        self._call(
            "PUT",
            f"/workers/{name}/copies/{project_id}",
            {
                "status": status,
                "source": source,
                "started_at": started_at.isoformat(),
                "error": error[-2000:] if error else None,
            },
        )


@dataclass
class ApiIssuer:
    """Has the API sign the job's gateway key; the CA never leaves the API."""

    api: Api

    def sign(self, public_key: Path, job_id: str, destinations: list[str], runtime_host: str | None = None) -> Path:
        cert = public_key.with_name(public_key.name.removesuffix(".pub") + "-cert.pub")
        cert.write_text(self.api.certificate(job_id, public_key.read_text(), destinations, runtime_host))
        return cert


ROLES = ("all", "syncs", "playbooks")
LIBRARY_ROLES = ("all", "syncs")  # the Library's jobs run as syncs (the API's dispatch.py)
HEARTBEAT_SECONDS = 15


def version() -> str:
    try:
        return metadata.version("glodrik-worker")
    except metadata.PackageNotFoundError:
        return "unknown"


@dataclass
class LibraryCapacity:
    """Library jobs at a time and versions each imports at once; locked: set in the environment."""

    cpus: int
    jobs: int
    threads: int
    locked: list[str]


def library_capacity(
    env: Mapping[str, str], cpus: int | None = None, chosen: tuple[int | None, int | None] = (None, None)
) -> LibraryCapacity:
    """The environment's GLODRIK_WORKER_LIBRARY_JOBS and _THREADS win, then what an admin chose (the heartbeat's
    answer), then the CPUs: a job per 4, the CPUs shared among the jobs (an import is an ansible-doc run, one CPU
    and about 150 MB while it lasts)."""
    cpus = max(1, cpus or os.process_cpu_count() or 1)
    env_jobs = _positive(env, "GLODRIK_WORKER_LIBRARY_JOBS")
    env_threads = _positive(env, "GLODRIK_WORKER_LIBRARY_THREADS")
    jobs = env_jobs or chosen[0] or max(1, cpus // 4)
    threads = env_threads or chosen[1] or max(1, cpus // jobs)
    locked = [k for k, v in (("jobs", env_jobs), ("threads", env_threads)) if v]
    return LibraryCapacity(cpus, jobs, threads, locked)


def _positive(env: Mapping[str, str], name: str) -> int | None:
    value = env.get(name, "").strip()
    if not value:
        return None
    if not value.isdigit() or int(value) < 1:
        raise ValueError(f"{name}: a number from 1, not {value!r}")
    return int(value)


class Slots:
    """Up to limit at a time; the limit may change while slots are taken."""

    def __init__(self, limit: int) -> None:
        self.cond = threading.Condition()
        self.limit, self.used = limit, 0

    def acquire(self) -> None:
        with self.cond:
            while self.used >= self.limit:
                self.cond.wait()
            self.used += 1

    def release(self) -> None:
        with self.cond:
            self.used -= 1
            self.cond.notify_all()

    def resize(self, limit: int) -> None:
        with self.cond:
            self.limit = limit
            self.cond.notify_all()

    def drain(self) -> None:
        """Waits until none is taken."""
        with self.cond:
            while self.used:
                self.cond.wait()


class Worker:
    """Runs the jobs the API assigns to it (<prefix>:worker:<name>, see the API's dispatch.py)."""

    def __init__(
        self,
        api: Api,
        v: valkey.Valkey,
        prefix: str,
        name: str,
        role: str = "all",
        env: Mapping[str, str] | None = None,
    ) -> None:
        if role not in ROLES:
            raise ValueError(f"GLODRIK_WORKER_JOBS: one of {list(ROLES)}, not {role!r}")
        self.api, self.v, self.prefix, self.name, self.role = api, v, prefix, name, role
        self.queue = f"{prefix}:worker:{name}"
        self.events = f"{prefix}:events"
        self.stopping = False
        self.env = env or {}
        self.library = library_capacity(self.env)
        self.library_slots = Slots(self.library.jobs)
        self.running_lock = threading.Lock()
        self.running = 0  # jobs running now, for the heartbeat

    def configure_library(self, jobs: int | None, threads: int | None) -> bool:
        """An admin's choice from the heartbeat's answer; the environment still wins. A new number of jobs
        applies to the next one taken, new threads to the next job. Whether anything changed."""
        new = library_capacity(self.env, self.library.cpus, (jobs, threads))
        if new == self.library:
            return False
        log.info("library jobs: %d at a time, %d versions each at once", new.jobs, new.threads)
        self.library = new
        self.library_slots.resize(new.jobs)
        return True

    def _count(self, delta: int) -> None:
        with self.running_lock:
            self.running += delta

    def ensure_group(self) -> None:
        try:
            self.v.xgroup_create(self.queue, JOB_GROUP, id="0", mkstream=True)
        except valkey.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

    def report_copy(
        self, project_id: str, source: str, status: str, started: datetime, error: str | None = None
    ) -> None:
        try:
            self.api.copy(self.name, project_id, status, source, started, error)
        except (ApiError, OSError) as e:
            log.warning("project %s: couldn't report the copy (%s): %s", project_id, status, e)

    def run_job(self, job_id: str) -> None:
        with telemetry.job(job_id) as outcome:
            self._run_job(job_id, outcome)

    def _run_job(self, job_id: str, outcome: dict) -> None:
        if not self.api.start(job_id, self.name):
            outcome["status"] = "skipped"
            log.info("job %s: not pending any more, skipped", job_id)
            return
        log.info("job %s: started", job_id)
        sent = 0
        masker = Masker([])

        def on_event(ev: dict) -> None:
            nonlocal sent
            self.v.xadd(self.events, {"job_id": job_id, "event": json.dumps(ev)}, maxlen=1_000_000, approximate=True)
            sent += 1

        cancel_key = f"{self.prefix}:cancel:{job_id}"

        def canceled() -> bool:  # set by the API (queue.request_cancel)
            return bool(self.v.exists(cancel_key))

        try:
            spec = parse_any(self.api.spec(job_id))
            masker = Masker(spec.secrets(), spec.mask_patterns)
            outcome["kind"] = (
                "project_sync"
                if isinstance(spec, SyncSpec)
                else "inventory_sync"
                if isinstance(spec, InventorySyncSpec)
                else "library_import"
                if isinstance(spec, LibraryImportSpec)
                else "library_sync"
                if isinstance(spec, LibrarySyncSpec)
                else "playbook"
            )
            if isinstance(spec, LibraryImportSpec | LibrarySyncSpec):
                done = runner.run_library(
                    spec, self.api, on_event=on_event, canceled=canceled, threads=self.library.threads
                )
                status = outcome["status"] = STATUS.get(done.status, "error")
                self.api.finish(
                    job_id,
                    status=status,
                    rc=done.rc,
                    ee_digest=done.ee_digest,
                    event_count=sent,
                    error=done.error,
                    warnings=done.warnings[:20],
                    library=done.result,
                )
                if done.error:
                    log.info("job %s: %s %s: %s", job_id, outcome["kind"], status, done.error)
                else:
                    log.info("job %s: %s %s", job_id, outcome["kind"], status)
                return
            if isinstance(spec, SyncSpec):
                synced = runner.run_sync(spec, on_event=on_event, canceled=canceled)
                status = outcome["status"] = STATUS.get(synced.status, "error")
                self.api.finish(
                    job_id,
                    status=status,
                    rc=synced.rc,
                    ee_digest=synced.ee_digest,
                    event_count=sent,
                    project_revision=synced.revision,
                    playbooks=synced.playbooks,
                    error=synced.error,
                    project_submodules=[asdict(sm) for sm in synced.submodules],
                    project_content_revision=synced.content,
                    catalog=synced.catalog,
                    synced_branch=synced.branch,
                    project_source=projects.own_source(),
                )
                log.info("job %s: sync %s (%s, %d playbooks)", job_id, status, synced.revision, len(synced.playbooks))
                return
            if isinstance(spec, InventorySyncSpec):
                synced = runner.run_inventory_sync(spec, on_event=on_event, on_copy=self.report_copy, canceled=canceled)
                status = outcome["status"] = STATUS.get(synced.status, "error")
                self.api.finish(
                    job_id,
                    status=status,
                    rc=synced.rc,
                    ee_digest=synced.ee_digest,
                    event_count=sent,
                    error=synced.error,
                    warnings=synced.warnings,
                    inventory=synced.inventory,
                    inventory_partial=synced.partial,
                )
                log.info("job %s: inventory sync %s", job_id, status)
                return

            def on_scope(hosts: list[str]) -> None:  # for "hosts processed" while the job runs
                try:
                    self.api.scope(job_id, hosts)
                except (ApiError, OSError) as e:
                    log.warning("job %s: couldn't report its scope: %s", job_id, e)

            result = runner.run(
                spec,
                on_event=on_event,
                issuer=ApiIssuer(self.api),
                on_copy=self.report_copy,
                canceled=canceled,
                on_scope=on_scope,
                fetch_upload=lambda: self.api.upload(job_id),
            )
            status = outcome["status"] = STATUS.get(result.status, "error")
            self.api.finish(
                job_id,
                status=status,
                rc=result.rc,
                ee_digest=result.ee_digest,
                scope=result.scope,
                event_count=sent,
                error=result.error,
                warnings=result.warnings,
            )
            log.info("job %s: %s (rc %s, %d events)", job_id, status, result.rc, sent)
        except Exception as e:  # noqa: BLE001 - reported to the API
            error = masker.text(f"{type(e).__name__}: {e}")
            log.error("job %s: %s", job_id, error)
            try:
                self.api.finish(job_id, status="error", error=error[:10000], event_count=sent)
            except ApiError:
                log.exception("job %s: could not report the error", job_id)

    def serve(self) -> None:
        self.ensure_group()
        # Entries this worker read before a crash come first; their jobs are
        # running or finished by now, so start() refuses them and they're acknowledged.
        cursor = "0"
        while not self.stopping:
            try:
                resp = self.v.xreadgroup(JOB_GROUP, self.name, {self.queue: cursor}, count=1, block=2000)
            except (valkey.exceptions.ConnectionError, valkey.exceptions.TimeoutError) as e:
                # Valkey gone for a while (restarted, the host asleep): wait and read again, as the heartbeat does.
                log.warning("queue %s: %s; trying again in 5 s", self.queue, e)
                time.sleep(5)
                continue
            entries = resp[0][1] if resp else []
            if cursor == "0" and not entries:
                cursor = ">"
                continue
            for entry_id, fields in entries:
                job_id = fields[b"job_id"].decode()
                if cursor == ">" and fields.get(b"kind", b"").startswith(b"library_"):
                    self.library_slots.acquire()  # waits for a free slot, so the queue isn't read ahead
                    self._count(1)
                    threading.Thread(
                        target=self._run_library, args=(entry_id, job_id), name=f"job-{job_id}", daemon=True
                    ).start()
                    continue
                self._count(1)
                try:
                    self.run_job(job_id)
                finally:
                    self._count(-1)
                self.v.xack(self.queue, JOB_GROUP, entry_id)
        self.library_slots.drain()  # Library jobs still running finish first

    def _run_library(self, entry_id, job_id: str) -> None:
        try:
            self.run_job(job_id)
            self.v.xack(self.queue, JOB_GROUP, entry_id)
        except Exception:
            log.exception("job %s: the library job broke", job_id)
        finally:
            self._count(-1)
            self.library_slots.release()


class Heartbeat(threading.Thread):
    """Registers the worker and keeps it online in the API every 15 s. Asks the copier for a full copy when
    an admin requests a resync, and every self_heal_minutes while down if self-healing is on."""

    def __init__(
        self,
        worker: Worker,
        copier: Copier | None,
        inspector: Inspector | None = None,
        checker: gatecheck.Checker | None = None,
    ) -> None:
        super().__init__(name="glodrik-heartbeat", daemon=True)
        self.worker, self.copier, self.inspector = worker, copier, inspector
        self.checker = checker if checker is not None else gatecheck.Checker()
        self.stopping = threading.Event()
        self.state: str | None = None
        self.last_heal = time.monotonic()

    def beat(self) -> dict:
        w = self.worker
        fields: dict[str, Any] = {}
        if w.role in images_roles():
            try:
                fields["images"] = images.local_images()
            except (OSError, subprocess.SubprocessError) as e:
                log.warning("couldn't list the images: %s", e)
        if checks := self.checker.run():  # none to check: none sent, and the metric forgets them
            fields["gateway_checks"] = checks
        if w.role in LIBRARY_ROLES:
            fields["library"] = asdict(w.library)
        answer = w.api.heartbeat(
            w.name, role=w.role, source=projects.own_source(), version=version(), running=w.running, **fields
        )
        if w.role in LIBRARY_ROLES and w.configure_library(answer.get("library_jobs"), answer.get("library_threads")):
            # Report the new capacity right away, not a heartbeat later.
            w.api.heartbeat(
                w.name,
                role=w.role,
                source=projects.own_source(),
                version=version(),
                running=w.running,
                library=asdict(w.library),
            )
        telemetry.follow(answer.get("telemetry"))  # the settings page's OTLP endpoint
        self.checker.targets = answer.get("gateways") or []
        if self.inspector is not None:
            for ee_id in answer.get("inspect") or []:
                self.inspector.request(ee_id)
        if answer.get("state") != self.state:
            log.info("worker %s is %s", w.name, answer.get("state"))
            self.state = answer.get("state")
        if self.copier is not None:
            if answer.get("resync"):
                log.info("resync requested")
                self.copier.request_all()
            elif (
                answer.get("state") == "down"
                and answer.get("self_heal")
                and time.monotonic() - self.last_heal >= 60 * int(answer.get("self_heal_minutes") or 5)
            ):
                log.info("down: self-healing, copying everything again")
                self.last_heal = time.monotonic()
                self.copier.request_all()
        return answer

    def run(self) -> None:
        while not self.stopping.is_set():
            try:
                self.beat()
                wait = HEARTBEAT_SECONDS
            except (ApiError, OSError) as e:
                log.warning("heartbeat failed: %s", e)
                wait = 3  # the API may be starting: don't stay unregistered for long
            self.stopping.wait(wait)

    def stop(self) -> None:
        self.stopping.set()


def images_roles() -> tuple[str, ...]:
    """Workers that run playbooks, and so have execution environments."""
    return ("all", "playbooks")


class Inspector(threading.Thread):
    """Inspects the execution environments the API asks for with the heartbeat's answer, one at a time: pulls the
    image as its pull policy says and runs scripts/ee_inspect.sh in it, without network (images.inspect)."""

    def __init__(self, worker: Worker) -> None:
        super().__init__(name="glodrik-inspector", daemon=True)
        self.worker = worker
        self.queue: list[str] = []
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.lock = threading.Lock()

    def request(self, ee_id: str) -> None:
        with self.lock:
            if ee_id not in self.queue:
                self.queue.append(ee_id)
        self.wake.set()

    def inspect(self, ee_id: str) -> None:
        api = self.worker.api
        try:
            spec = api.ee_spec(ee_id)
        except ApiError as e:
            log.warning("execution environment %s: no spec: %s", ee_id, e)
            return
        reg = spec.get("ee_registry")
        registry = Registry(reg["host"], reg["username"], reg["password"]) if reg else None
        masker = Masker([registry.password] if registry else [])
        workdir = runner.job_root() / f"inspect-{ee_id}"
        workdir.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            found = images.inspect(
                spec["ee_image"],
                spec.get("ee_pull") or "missing",
                registry,
                workdir,
                [
                    containers.podman(),
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--pull=never",
                    "--userns",
                    runner.EE_USERNS,
                    "--security-opt",
                    runner._label(),
                ],
            )
            api.inspection(ee_id, "ok", inspection=found)
            log.info(
                "execution environment %s: inspected %s (ansible-core %s)",
                ee_id,
                spec["ee_image"],
                found.get("ansible_core"),
            )
        except (images.PullError, images.InspectError, OSError, subprocess.SubprocessError) as e:
            log.warning("execution environment %s: inspection failed: %s", ee_id, masker.text(str(e)))
            try:
                api.inspection(ee_id, "failed", error=masker.text(str(e)))
            except ApiError as e2:
                log.warning("execution environment %s: couldn't report: %s", ee_id, e2)
        except ApiError as e:
            log.warning("execution environment %s: couldn't report: %s", ee_id, e)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def run(self) -> None:
        while not self.stopping.is_set():
            self.wake.wait(5)
            self.wake.clear()
            while True:
                with self.lock:
                    if not self.queue:
                        break
                    ee_id = self.queue.pop(0)
                self.inspect(ee_id)

    def stop(self) -> None:
        self.stopping.set()
        self.wake.set()


class Previewer(threading.Thread):
    """Works out the variable previews the API puts on <prefix>:previews:<name>, one at a time, beside the jobs
    (preview.py): they take seconds and run no task, so a long job doesn't hold them up."""

    def __init__(self, worker: Worker, v: valkey.Valkey) -> None:
        super().__init__(name="glodrik-previewer", daemon=True)
        self.worker, self.v = worker, v
        self.queue = f"{worker.prefix}:previews:{worker.name}"

    def work(self, preview_id: str) -> None:
        api = self.worker.api
        found = api.preview_spec(preview_id, self.worker.name)
        if found is None:
            return
        masker = Masker([])
        try:
            spec = parse_any(found["spec"])
            masker = Masker(spec.secrets(), spec.mask_patterns)
            if not isinstance(spec, JobSpec):
                raise preview.PreviewError("not a playbook job's spec")
            result = preview.run_preview(spec, found["host"], on_copy=self.worker.report_copy)
            api.preview_finish(preview_id, "done", result=result)
            log.info("variable preview %s: done", preview_id)
        except Exception as e:  # noqa: BLE001 - reported to the API
            error = masker.text(str(e) if isinstance(e, preview.PreviewError) else f"{type(e).__name__}: {e}")
            log.warning("variable preview %s: %s", preview_id, error)
            try:
                api.preview_finish(preview_id, "failed", error=error)
            except ApiError, OSError:
                log.exception("variable preview %s: couldn't report", preview_id)

    def run(self) -> None:
        try:
            self.v.xgroup_create(self.queue, JOB_GROUP, id="0", mkstream=True)
        except valkey.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise
        while not self.worker.stopping:
            try:
                resp = self.v.xreadgroup(JOB_GROUP, self.worker.name, {self.queue: ">"}, count=1, block=2000)
            except (valkey.exceptions.ConnectionError, valkey.exceptions.TimeoutError) as e:
                log.warning("queue %s: %s; trying again in 5 s", self.queue, e)
                time.sleep(5)
                continue
            for entry_id, fields in resp[0][1] if resp else []:
                try:
                    self.work(fields[b"preview_id"].decode())
                except (ApiError, OSError) as e:
                    log.warning("variable preview: %s", e)
                self.v.xack(self.queue, JOB_GROUP, entry_id)


class Copier(threading.Thread):
    """Copies the sync worker's clones (docs: design/projects.md and workers.md): each synced project right
    after its sync (<prefix>:synced), and every project on request (at start, resync, self-healing). Each
    copy is reported to the API; a copy failing all its attempts takes the worker down there."""

    def __init__(self, worker: Worker, v: valkey.Valkey, prefix: str) -> None:
        super().__init__(name="glodrik-copier", daemon=True)
        self.worker, self.v, self.stream = worker, v, f"{prefix}:synced"
        self.stopping = threading.Event()
        self.all_requested = threading.Event()

    def request_all(self) -> None:
        self.all_requested.set()

    def tail(self) -> str:
        """The announcements' last entry now: everything after it is read, also while copying everything."""
        latest = self.v.xrevrange(self.stream, count=1)
        return latest[0][0] if latest else "0-0"

    def run(self) -> None:
        last = self.tail()  # everything before comes with the full copy
        while not self.stopping.is_set():
            try:
                if self.all_requested.is_set():
                    self.all_requested.clear()
                    self.copy_all()
                resp = self.v.xread({self.stream: last}, count=10, block=1000)
                for _stream, entries in resp or []:
                    for entry_id, fields in entries:
                        last = entry_id
                        synced = {k.decode(): v.decode() for k, v in fields.items()}
                        self.copy(synced.get("project_id", ""), synced.get("source", ""))
            except Exception:  # noqa: BLE001 - keep copying later syncs
                log.exception("copier failed, retrying")
                self.stopping.wait(5)

    def copy_all(self) -> None:
        targets = self.worker.api.projects(self.worker.name)
        ok = sum(self.copy(t["project_id"], t["source"]) for t in targets)
        log.info("copied %d of %d projects", ok, len(targets))

    def copy(self, project_id: str, source: str) -> bool:
        """Reports the copy; failed takes the worker down in the API, unless the source lacks the project."""
        if not source or source == projects.own_source():
            return True
        started = datetime.now(UTC)
        self.worker.report_copy(project_id, source, "copying", started)
        try:
            projects.pull(project_id, source)
        except projects.SourceMissing as e:
            log.warning("project %s: %s", project_id, e)
            self.worker.report_copy(project_id, source, "missing", started, str(e))
            return False
        except (projects.ProjectError, OSError) as e:
            log.warning("project %s: %s", project_id, e)
            self.worker.report_copy(project_id, source, "failed", started, str(e))
            return False
        self.worker.report_copy(project_id, source, "ok", started)
        log.info("project %s: copied from %s", project_id, source)
        return True

    def stop(self) -> None:
        self.stopping.set()


SYNCED_MAXLEN = 10000  # as the API's queue.announce_sync


class Cleanup(threading.Thread):
    """Cleanup and retention of the project cache (docs: design/projects.md): every interval (and first a
    few minutes after start) removes clones of projects that no longer exist, and on a worker that syncs,
    drops the refs of commits the API no longer lists and runs git gc. Copying workers get the result with
    their next copy; a cleanup that removed something is announced like a sync, so they copy at once."""

    def __init__(self, worker: Worker, interval: float, first: float = 300.0) -> None:
        super().__init__(name="glodrik-cleanup", daemon=True)
        self.worker, self.interval, self.first = worker, interval, first
        self.stopping = threading.Event()

    def run(self) -> None:
        wait = self.first
        while not self.stopping.wait(wait):
            wait = self.interval
            try:
                self.clean()
            except Exception:  # noqa: BLE001 - try again next time
                log.exception("cleanup failed, retrying in %d s", self.interval)

    def clean(self) -> None:
        w = self.worker
        cached = projects.cached_projects()  # before asking: a project created meanwhile is in the answer
        plan = w.api.retention(w.name)
        keep = {p["project_id"]: set(p["keep"]) for p in plan["projects"]}
        for project_id in sorted(cached - keep.keys()):
            projects.remove(project_id)
            log.info("project %s: removed the clone, the project no longer exists", project_id)
        if w.role == "playbooks" or not plan.get("prune"):
            return  # copying workers mirror the sync worker's clones
        source = projects.own_source()
        for project_id in sorted(cached & keep.keys()):
            if self.stopping.is_set():
                return

            def ask(project_id=project_id) -> set[str] | None:
                # Under the project's lock: the commits the API knows of now, unless a sync isn't reported yet.
                answer = w.api.retention(w.name, project_id)
                found = [p for p in answer["projects"] if p["project_id"] == project_id]
                if not answer.get("prune") or not found or found[0]["syncing"]:
                    return None
                return set(found[0]["keep"])

            try:
                done = projects.prune(project_id, ask, runner.EE_UID)
            except (projects.ProjectError, OSError, subprocess.SubprocessError, ApiError) as e:
                log.warning("project %s: %s", project_id, e)
                continue
            if done.lfs_error:
                log.warning("project %s: LFS objects not checked: %s", project_id, done.lfs_error)
            if done.refs:
                log.info(
                    "project %s: dropped %d commits older than %d days, %d LFS objects",
                    project_id,
                    done.refs,
                    plan.get("retention_days", 0),
                    done.lfs,
                )
                if source:
                    w.v.xadd(
                        f"{w.prefix}:synced",
                        {"project_id": project_id, "source": source, "revision": ""},
                        maxlen=SYNCED_MAXLEN,
                        approximate=True,
                    )

    def stop(self) -> None:
        self.stopping.set()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    env = os.environ
    telemetry.setup("glodrik-worker", version(), env.get("GLODRIK_WORKER_NAME") or socket.gethostname())
    prefix = env.get("GLODRIK_VALKEY_PREFIX", "glodrik")
    worker = Worker(
        Api(env["GLODRIK_API_URL"], env["GLODRIK_WORKER_TOKEN"]),
        valkey.Valkey.from_url(env["GLODRIK_VALKEY_URL"]),
        prefix,
        # Stable across restarts: the API knows the worker, its copies and its queue by this name.
        env.get("GLODRIK_WORKER_NAME") or socket.gethostname(),
        env.get("GLODRIK_WORKER_JOBS", "all"),
        env,
    )
    # The worker's figures for the API's metrics store go through Valkey (metricpoints.py, the API's metrics_store.py).
    metrics_stream = f"{prefix}:metrics"
    telemetry.watch_disk(projects.cache_root())
    metricpoints.set_sink(
        lambda batch: worker.v.xadd(metrics_stream, {"batch": json.dumps(batch)}, maxlen=200_000, approximate=True)
    )
    copier = None
    if worker.role == "playbooks":
        copier = Copier(worker, valkey.Valkey.from_url(env["GLODRIK_VALKEY_URL"]), prefix)
        copier.request_all()  # everything, at start
    inspector = Inspector(worker) if worker.role in images_roles() else None
    # Variable previews run in a template's EE, so on the workers that run playbooks.
    previewer = (
        Previewer(worker, valkey.Valkey.from_url(env["GLODRIK_VALKEY_URL"])) if worker.role in images_roles() else None
    )
    heartbeat = Heartbeat(worker, copier, inspector)
    try:
        heartbeat.beat()  # registered before copying and taking jobs
    except (ApiError, OSError) as e:
        log.warning("couldn't register yet (%s); retrying with the heartbeat", e)
    heartbeat.start()
    if inspector is not None:
        inspector.start()
    if previewer is not None:
        previewer.start()
    if copier is not None:
        copier.start()
    cleanup_interval = float(env.get("GLODRIK_PROJECT_CLEANUP_INTERVAL", "3600"))
    if cleanup_interval > 0:
        Cleanup(worker, cleanup_interval).start()

    def stop(_signum, _frame):
        log.info("stopping after the current job")
        worker.stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info(
        "worker %s (%s) waiting for jobs; library jobs: %d at a time, %d versions each at once",
        worker.name,
        worker.role,
        worker.library.jobs,
        worker.library.threads,
    )
    worker.serve()
