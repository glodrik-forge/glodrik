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

Jobs run in threads: playbook jobs, project and inventory syncs up to GLODRIK_WORKER_PARALLEL_JOBS at a time, and
beside them Library jobs (the entry's kind: library_import, library_sync) up to GLODRIK_WORKER_LIBRARY_JOBS, each
importing GLODRIK_WORKER_LIBRARY_THREADS versions at once, and one update of a Glodrik machine (kind update). A job
without a free slot waits in its pool, in order, and doesn't hold up the other pools; its queue entry stays
unacknowledged, so a restarted worker takes it again.

Settings: GLODRIK_API_URL, GLODRIK_WORKER_TOKEN, GLODRIK_VALKEY_URL,
GLODRIK_VALKEY_PREFIX (default "glodrik"), GLODRIK_WORKER_NAME (default the
hostname; set it for several workers on one machine), GLODRIK_WORKER_JOBS
("all", "syncs" or "playbooks", default "all"), GLODRIK_WORKER_ZONE (the worker zone it runs the jobs of, made at
its first heartbeat; unset: the main zone), GLODRIK_WORKER_PARALLEL_JOBS (job_capacity),
GLODRIK_WORKER_LIBRARY_JOBS and GLODRIK_WORKER_LIBRARY_THREADS (library_capacity; an admin may choose all three in
the UI, the environment wins), plus the runner's container
settings and, for git projects,
GLODRIK_MANAGEMENT_EE, GLODRIK_PROJECT_CACHE, GLODRIK_PROJECT_SOURCE,
GLODRIK_PROJECT_SSH_KEY and GLODRIK_PROJECT_PULL_TIMEOUT (projects.py). Gateway
certificates come from the API; GLODRIK_DEV_CA is only for `run`.

The worker registers with the API and keeps a heartbeat (Heartbeat); the API
assigns jobs to it on <prefix>:worker:<name>. A
worker taking only playbooks copies the sync worker's clones (Copier): all of
them at start, on resync and when self-healing, and each project right after
its sync (<prefix>:synced). A worker without a job's commit gets it from the API, in a zone always: the
workers that sync projects make those archives when the heartbeat's answer asks for them (archives.py).

A worker that runs playbooks also works out variable previews (Previewer, preview.py), from its own queue
<prefix>:previews:<name>, beside its jobs.

A worker that runs playbooks reports the images it has with its heartbeat, and the API may give it execution
environments to inspect in its answer (Inspector, images.py).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import signal
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

import valkey

from . import archives, containers, gatecheck, images, metricpoints, preview, projects, runner, telemetry, valkeyurl
from .mask import Masker
from .spec import InventorySyncSpec, JobSpec, LibraryImportSpec, LibrarySyncSpec, Registry, SyncSpec, parse_any

log = logging.getLogger("glodrik.worker")

JOB_GROUP = "workers"
STATUS = {"successful": "successful", "failed": "failed", "canceled": "canceled"}


class ApiError(RuntimeError):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"the backend answered {status}: {_detail(detail)}")
        self.status = status


# How long a running job waits for Valkey, the API or its database to come back, longer than the update of their
# machine takes.
AWAY_SECONDS = 600


def _away(e: ApiError | OSError) -> bool:
    """Whether the API can't be reached or answers that it's being updated or misses its database."""
    return e.status in (502, 503, 504) if isinstance(e, ApiError) else True


def _patiently[T](job_id: str, what: str, call: Callable[[], T]) -> T:
    """The call's result, a few seconds later if the API is away: the job would fail otherwise."""
    deadline = time.monotonic() + AWAY_SECONDS
    while True:
        try:
            return call()
        except (ApiError, OSError) as e:
            if not _away(e) or time.monotonic() > deadline:
                raise
            log.warning("job %s: couldn't %s: %s; trying again in 5 s", job_id, what, e)
            time.sleep(5)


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
    _context: ssl.SSLContext | None = field(default=None, init=False, repr=False)

    def _tls(self) -> ssl.SSLContext | None:
        """For an API over HTTPS, such as a worker on another machine through the proxy's worker port: the system's
        CAs and Glodrik's own certificate (GLODRIK_TRUSTED_CA), which the installer may have made itself."""
        if not self.url.startswith("https:"):
            return None
        if self._context is None:
            self._context = ssl.create_default_context()
            if pem := projects.trusted_ca():
                self._context.load_verify_locations(cadata=pem)
        return self._context

    def _call(self, method: str, path: str, body: dict | None = None, timeout: float = 30) -> Any:
        req = urllib.request.Request(  # noqa: S310
            f"{self.url.rstrip('/')}/api/internal{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers=telemetry.inject({"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}),
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._tls()) as r:  # noqa: S310
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode(errors="replace")[:2000]) from None

    def start(self, job_id: str, worker: str, restarted: bool = False) -> bool:
        try:
            self._call(
                "POST", f"/jobs/{job_id}/start", {"worker": worker, **({"restarted": True} if restarted else {})}
            )
            return True
        except ApiError as e:
            if e.status in (404, 409):
                return False
            raise

    def spec(self, job_id: str) -> dict:
        return _patiently(job_id, "get what it runs", lambda: self._call("GET", f"/jobs/{job_id}/spec"))

    def upload(self, job_id: str) -> bytes:
        """A test run's working copy (tar.gz)."""
        req = urllib.request.Request(  # noqa: S310
            f"{self.url.rstrip('/')}/api/internal/jobs/{job_id}/upload",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=300, context=self._tls()) as r:  # noqa: S310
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
            with urllib.request.urlopen(req, timeout=300, context=self._tls()) as r, dest.open("xb") as f:  # noqa: S310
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
                with urllib.request.urlopen(req, timeout=600, context=self._tls()) as r:  # noqa: S310
                    r.read()
            except urllib.error.HTTPError as e:
                raise ApiError(e.code, e.read().decode(errors="replace")[:2000]) from None

    def project_archive(self, project_id: str, revision: str, dest: Path) -> None:
        """A commit's archive for a worker that didn't sync it (archives.py), into dest, checked against its SHA-256."""
        req = urllib.request.Request(  # noqa: S310
            f"{self.url.rstrip('/')}/api/internal/projects/{project_id}/archives/{revision}",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        digest = hashlib.sha256()
        try:
            with urllib.request.urlopen(req, timeout=300, context=self._tls()) as r, dest.open("xb") as f:  # noqa: S310
                expected = r.headers.get("X-Glodrik-SHA256", "")
                while chunk := r.read(1024 * 1024):
                    digest.update(chunk)
                    f.write(chunk)
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode(errors="replace")[:2000]) from None
        if digest.hexdigest() != expected:
            raise archives.ArchiveError("the project's archive from the API doesn't match its SHA-256")

    def put_project_archive(self, project_id: str, revision: str, sha256: str, path: Path) -> None:
        """A commit's archive for the other workers (archives.py), for the API to keep."""
        with path.open("rb") as f:
            req = urllib.request.Request(  # noqa: S310
                f"{self.url.rstrip('/')}/api/internal/projects/{project_id}/archives/{revision}",
                method="PUT",
                data=f,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Content-Type": "application/gzip",
                    "Content-Length": str(path.stat().st_size),
                    "X-Glodrik-SHA256": sha256,
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=1800, context=self._tls()) as r:  # noqa: S310
                    r.read()
            except urllib.error.HTTPError as e:
                raise ApiError(e.code, e.read().decode(errors="replace")[:2000]) from None

    def library_versions(self, job_id: str, versions: list[dict]) -> None:
        """Versions a Library sync imported, after their tarballs, for the API to file right away."""
        self._call("POST", f"/jobs/{job_id}/library-versions", {"versions": versions}, timeout=300)

    def finish(self, job_id: str, **fields) -> None:
        """The job's result. While the API is away (its machine is being updated), it's sent again: a job without a
        result would seem to run forever."""
        deadline, again = time.monotonic() + AWAY_SECONDS, False
        while True:
            try:
                # An inventory sync's result may be large, and the API applies it before answering.
                self._call("POST", f"/jobs/{job_id}/finish", fields, timeout=300)
                return
            except (ApiError, OSError) as e:
                if again and isinstance(e, ApiError) and e.status == 409:
                    return  # it had arrived, only the answer was lost
                if not _away(e) or time.monotonic() > deadline:
                    raise
                log.warning("job %s: couldn't report its result: %s; trying again in 5 s", job_id, e)
                again = True
                time.sleep(5)

    def step(self, job_id: str, step: str) -> None:
        self._call("PUT", f"/jobs/{job_id}/step", {"step": step[:500]})

    def scope(self, job_id: str, hosts: list[str]) -> None:
        self._call("PUT", f"/jobs/{job_id}/scope", {"hosts": hosts})

    def certificate(
        self, job_id: str, public_key: str, destinations: list[str], runtime_host: str | None = None
    ) -> str:
        body = {
            "public_key": public_key,
            "destinations": destinations,
            **({"runtime_host": runtime_host} if runtime_host else {}),
        }
        return _patiently(
            job_id, "get its certificate", lambda: self._call("POST", f"/jobs/{job_id}/certificate", body)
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

    def release_tags(self, image: str, tags: list[str], error: str | None = None) -> None:
        """The tags of an image that the heartbeat's answer asked for, or why they couldn't be listed."""
        self._call("PUT", "/release-tags", {"image": image, "tags": tags, "error": error[-10000:] if error else None})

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


# What the defaults plan with, in MB (measured 2026-12-13): the system and Glodrik's services, a job's execution
# environment with 5 forks and its broker, a Library import (an ansible-doc run), a Library sync's batch of downloads.
RESERVED_MB, JOB_MB, IMPORT_MB, BATCH_MB = 1536, 512, 150, 256
CGROUP_MEMORY = Path("/sys/fs/cgroup/memory.max")


def memory_mb() -> int:
    """The machine's RAM, or the worker's container's limit if it's lower."""
    total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    try:
        total = min(total, int(CGROUP_MEMORY.read_text()))
    except OSError, ValueError:  # no cgroup v2, or "max"
        pass
    return max(1, total // (1024 * 1024))


def _share(memory: int) -> int:
    """Half of the RAM beside the services, in MB: one for the jobs, one for the Library's."""
    return max(0, memory - RESERVED_MB) // 2


@dataclass
class JobCapacity:
    """Playbook jobs, project and inventory syncs at a time; locked: set in the environment."""

    cpus: int
    memory_mb: int
    jobs: int
    locked: bool


def job_capacity(
    env: Mapping[str, str], cpus: int | None = None, memory: int | None = None, chosen: int | None = None
) -> JobCapacity:
    """The environment's GLODRIK_WORKER_PARALLEL_JOBS wins, then what an admin chose (the heartbeat's answer), then
    the machine: a job per 2 CPUs, as many as its RAM takes."""
    cpus = max(1, cpus or os.process_cpu_count() or 1)
    memory = memory or memory_mb()
    env_jobs = _positive(env, "GLODRIK_WORKER_PARALLEL_JOBS")
    jobs = env_jobs or chosen or max(1, min(cpus // 2, _share(memory) // JOB_MB))
    return JobCapacity(cpus, memory, jobs, env_jobs is not None)


@dataclass
class LibraryCapacity:
    """Library jobs at a time and versions each imports at once; locked: set in the environment."""

    cpus: int
    memory_mb: int
    jobs: int
    threads: int
    locked: list[str]


def library_capacity(
    env: Mapping[str, str],
    cpus: int | None = None,
    chosen: tuple[int | None, int | None] = (None, None),
    memory: int | None = None,
) -> LibraryCapacity:
    """The environment's GLODRIK_WORKER_LIBRARY_JOBS and _THREADS win, then what an admin chose (the heartbeat's
    answer), then the machine: a job per 4 CPUs, the CPUs shared among the jobs (an import uses one), as many as its
    RAM takes."""
    cpus = max(1, cpus or os.process_cpu_count() or 1)
    memory = memory or memory_mb()
    share = _share(memory)
    env_jobs = _positive(env, "GLODRIK_WORKER_LIBRARY_JOBS")
    env_threads = _positive(env, "GLODRIK_WORKER_LIBRARY_THREADS")
    jobs = env_jobs or chosen[0] or max(1, min(cpus // 4, share // (BATCH_MB + IMPORT_MB)))
    threads = env_threads or chosen[1] or max(1, min(cpus // jobs, (share // jobs - BATCH_MB) // IMPORT_MB))
    locked = [k for k, v in (("jobs", env_jobs), ("threads", env_threads)) if v]
    return LibraryCapacity(cpus, memory, jobs, threads, locked)


def _positive(env: Mapping[str, str], name: str) -> int | None:
    value = env.get(name, "").strip()
    if not value:
        return None
    if not value.isdigit() or int(value) < 1:
        raise ValueError(f"{name}: a number from 1, not {value!r}")
    return int(value)


class Pool:
    """Runs jobs in threads, up to limit at a time, the others in the order they came; the limit may change while
    jobs run. Stopped, it starts none of those waiting (their queue entries are still unacknowledged)."""

    def __init__(self, limit: int, work: Callable[[Any, str], None]) -> None:
        self.cond = threading.Condition()
        self.limit, self.work = limit, work
        self.used, self.stopped = 0, False
        self.waiting: deque[tuple[Any, str]] = deque()

    def submit(self, entry_id: Any, job_id: str) -> None:
        with self.cond:
            self.waiting.append((entry_id, job_id))
            self._fill()

    def _fill(self) -> None:
        """Starts what there are free slots for (holding cond)."""
        while self.waiting and self.used < self.limit and not self.stopped:
            entry_id, job_id = self.waiting.popleft()
            self.used += 1
            threading.Thread(target=self._run, args=(entry_id, job_id), name=f"job-{job_id}", daemon=True).start()

    def _run(self, entry_id: Any, job_id: str) -> None:
        try:
            self.work(entry_id, job_id)
        finally:
            with self.cond:
                self.used -= 1
                self._fill()
                self.cond.notify_all()

    def resize(self, limit: int) -> None:
        with self.cond:
            self.limit = limit
            self._fill()

    def stop(self) -> None:
        with self.cond:
            self.stopped = True

    def drain(self) -> None:
        """Waits until no job runs."""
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
        self.env = env or {}
        self.zone = self.env.get("GLODRIK_WORKER_ZONE", "").strip() or None
        self.queue = f"{prefix}:worker:{name}"
        self.events = f"{prefix}:events"
        self.stopping = False
        self.left_over: set[str] = set()  # jobs it had read before it was restarted
        self.library = library_capacity(self.env)
        self.capacity = job_capacity(self.env)
        self.jobs_pool = Pool(self.capacity.jobs, self._work)
        self.library_pool = Pool(self.library.jobs, self._work)
        self.update_pool = Pool(1, self._work)  # updates of Glodrik's machines
        self.running_lock = threading.Lock()
        self.running = 0  # jobs running now, for the heartbeat

    def configure_jobs(self, jobs: int | None) -> bool:
        """An admin's choice from the heartbeat's answer, applied at once (running jobs go on); the environment
        still wins. Whether anything changed."""
        new = job_capacity(self.env, self.capacity.cpus, self.capacity.memory_mb, jobs)
        if new == self.capacity:
            return False
        log.info("jobs: %d at a time", new.jobs)
        self.capacity = new
        self.jobs_pool.resize(new.jobs)
        return True

    def configure_library(self, jobs: int | None, threads: int | None) -> bool:
        """An admin's choice from the heartbeat's answer; the environment still wins. A new number of jobs
        applies to the next one taken, new threads to the next job. Whether anything changed."""
        new = library_capacity(self.env, self.library.cpus, (jobs, threads), self.library.memory_mb)
        if new == self.library:
            return False
        log.info("library jobs: %d at a time, %d versions each at once", new.jobs, new.threads)
        self.library = new
        self.library_pool.resize(new.jobs)
        return True

    def archive(self, project_id: str, revision: str, dest: Path) -> bool:
        """Downloads a commit this worker didn't sync from the API (archives.py), into dest. False if the API has
        none: the worker may copy the sync worker's clone then, except in a zone, which has no way there."""
        try:
            self.api.project_archive(project_id, revision, dest)
        except ApiError as e:
            if e.status == 404 and not self.zone:
                return False
            raise
        return True

    def zone_field(self) -> dict:
        """The heartbeat's zone: only when set, so an API from before zones still takes it."""
        return {"zone": self.zone} if self.zone else {}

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

    def _start(self, job_id: str) -> bool:
        """Tells the API the job starts; False: it isn't this worker's to run any more. While the API can't be
        reached, it's asked again every few seconds: the job would stay assigned to this worker otherwise."""
        while True:
            try:
                return self.api.start(job_id, self.name, job_id in self.left_over)
            except (ApiError, OSError) as e:
                if self.stopping:
                    raise
                log.warning("job %s: couldn't start it: %s; trying again in 5 s", job_id, e)
                time.sleep(5)

    def _send_event(self, job_id: str, ev: dict) -> None:
        """Puts the event on the stream. While Valkey is away (it restarts, or its Sentinels choose another primary,
        as when its machine is updated), the job waits; the API stores an event that arrives twice only once."""
        deadline = time.monotonic() + AWAY_SECONDS
        while True:
            try:
                self.v.xadd(
                    self.events, {"job_id": job_id, "event": json.dumps(ev)}, maxlen=1_000_000, approximate=True
                )
                return
            except (
                valkey.exceptions.ConnectionError,  # also while it loads its data
                valkey.exceptions.TimeoutError,
                valkey.exceptions.ReadOnlyError,  # a primary that has just become a replica
            ) as e:
                if time.monotonic() > deadline:
                    raise
                log.warning("job %s: couldn't send its output: %s; trying again in 2 s", job_id, e)
                time.sleep(2)

    def _run_job(self, job_id: str, outcome: dict) -> None:
        if not self._start(job_id):
            outcome["status"] = "skipped"
            log.info("job %s: not pending any more, skipped", job_id)
            return
        log.info("job %s: started", job_id)
        sent = 0
        masker = Masker([])

        def on_event(ev: dict) -> None:
            nonlocal sent
            self._send_event(job_id, ev)
            sent += 1

        def on_step(step: str) -> None:  # what the job does before its output starts
            try:
                self.api.step(job_id, masker.text(step))
            except (ApiError, OSError) as e:
                log.warning("job %s: couldn't report its step: %s", job_id, e)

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
                    spec,
                    self.api,
                    on_event=on_event,
                    canceled=canceled,
                    threads=self.library.threads,
                    on_step=on_step,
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
                synced = runner.run_sync(spec, on_event=on_event, canceled=canceled, on_step=on_step)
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
                synced = runner.run_inventory_sync(
                    spec,
                    on_event=on_event,
                    on_copy=self.report_copy,
                    canceled=canceled,
                    on_step=on_step,
                    archive=self.archive,
                )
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
                on_step=on_step,
                archive=self.archive,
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
                **({"facts": result.facts} if result.facts else {}),
            )
            log.info("job %s: %s (rc %s, %d events)", job_id, status, result.rc, sent)
        except Exception as e:  # noqa: BLE001 - reported to the API
            error = masker.text(f"{type(e).__name__}: {e}")
            log.error("job %s: %s", job_id, error)
            try:
                self.api.finish(job_id, status="error", error=error[:10000], event_count=sent)
            except ApiError, OSError:
                log.exception("job %s: could not report the error", job_id)

    def serve(self) -> None:
        self.ensure_group()
        # Entries this worker read before it ended come first: those that waited for a slot run now; the others' jobs
        # ended with it or are finished, so start() refuses them (the API ends those still running) and they're
        # acknowledged.
        cursor: Any = "0"
        while not self.stopping:
            try:
                resp = self.v.xreadgroup(JOB_GROUP, self.name, {self.queue: cursor}, count=1, block=2000)
            except (valkey.exceptions.ConnectionError, valkey.exceptions.TimeoutError) as e:
                # Valkey gone for a while (restarted, the host asleep): wait and read again, as the heartbeat does.
                log.warning("queue %s: %s; trying again in 5 s", self.queue, e)
                time.sleep(5)
                continue
            entries = resp[0][1] if resp else []
            if cursor != ">" and not entries:
                cursor = ">"
                continue
            for entry_id, fields in entries:
                if cursor != ">":
                    cursor = entry_id  # the next one left; this one is acknowledged only when its job is done
                    self.left_over.add(fields[b"job_id"].decode())
                kind = fields.get(b"kind", b"")
                pool = self.update_pool if kind == b"update" else self.jobs_pool
                pool = self.library_pool if kind.startswith(b"library_") else pool
                pool.submit(entry_id, fields[b"job_id"].decode())
        for pool in (self.jobs_pool, self.library_pool, self.update_pool):
            pool.stop()
        for pool in (self.jobs_pool, self.library_pool, self.update_pool):
            pool.drain()  # running jobs finish first

    def _work(self, entry_id: Any, job_id: str) -> None:
        self._count(1)
        try:
            self.run_job(job_id)
            self._ack(entry_id, job_id)
        except Exception:
            log.exception("job %s: the job broke", job_id)
        finally:
            self._count(-1)

    def _ack(self, entry_id: Any, job_id: str) -> None:
        try:
            self.v.xack(self.queue, JOB_GROUP, entry_id)
        except (valkey.exceptions.ConnectionError, valkey.exceptions.TimeoutError) as e:
            # Left unacknowledged: after a restart, the API refuses to start the job again.
            log.warning("job %s: couldn't acknowledge it: %s", job_id, e)


class Heartbeat(threading.Thread):
    """Registers the worker and keeps it online in the API every 15 s. Asks the copier for a full copy when
    an admin requests a resync, and every self_heal_minutes while down if self-healing is on."""

    def __init__(
        self,
        worker: Worker,
        copier: Copier | None,
        inspector: Inspector | None = None,
        checker: gatecheck.Checker | None = None,
        maker: archives.Maker | None = None,
    ) -> None:
        super().__init__(name="glodrik-heartbeat", daemon=True)
        self.worker, self.copier, self.inspector, self.maker = worker, copier, inspector, maker
        self.checker = checker if checker is not None else gatecheck.Checker()
        self.stopping = threading.Event()
        self.state: str | None = None
        self.api_version: str | None = None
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
            w.name,
            role=w.role,
            source=projects.own_source(),
            version=version(),
            running=w.running,
            capacity=asdict(w.capacity),
            **fields,
            **w.zone_field(),
        )
        changed = w.configure_jobs(answer.get("parallel_jobs"))
        if w.role in LIBRARY_ROLES:
            changed |= w.configure_library(answer.get("library_jobs"), answer.get("library_threads"))
        if changed:
            # Report the new capacity right away, not a heartbeat later.
            w.api.heartbeat(
                w.name,
                role=w.role,
                source=projects.own_source(),
                version=version(),
                running=w.running,
                capacity=asdict(w.capacity),
                **({"library": asdict(w.library)} if w.role in LIBRARY_ROLES else {}),
                **w.zone_field(),
            )
        telemetry.follow(answer.get("telemetry"))  # the settings page's OTLP endpoint
        self.checker.targets = answer.get("gateways") or []
        if self.maker is not None and answer.get("archives"):
            self.maker.request(answer["archives"])
        if self.inspector is not None:
            for ee_id in answer.get("inspect") or []:
                self.inspector.request(ee_id)
        if image := answer.get("release_tags"):
            threading.Thread(target=self.list_tags, args=(image,), name="glodrik-releases", daemon=True).start()
        if answer.get("state") != self.state:
            log.info("worker %s is %s", w.name, answer.get("state"))
            self.state = answer.get("state")
        if answer.get("version") != self.api_version:
            self.api_version = answer.get("version")
            if self.api_version and self.api_version != version():
                # During a rolling update, workers of the previous release still get jobs; older ones don't.
                if answer.get("compatible", True):
                    log.info("Glodrik is %s, this worker %s", self.api_version, version())
                else:
                    log.warning(
                        "Glodrik is %s, this worker %s: too old, it gets no jobs until it's updated",
                        self.api_version,
                        version(),
                    )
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

    def list_tags(self, image: str) -> None:
        """Glodrik's available releases, which the API asks one worker for (its updates.py)."""
        try:
            try:
                self.worker.api.release_tags(image, images.tags(image))
            except (images.TagsError, OSError) as e:
                log.warning("couldn't list Glodrik's releases: %s", e)
                self.worker.api.release_tags(image, [], str(e))
        except (ApiError, OSError) as e:
            log.warning("couldn't report Glodrik's releases: %s", e)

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
                runner.EE_UID,
                runner._label(),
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
            result = preview.run_preview(
                spec, found["host"], on_copy=self.worker.report_copy, archive=self.worker.archive
            )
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
    """Copies the sync worker's clones: each synced project right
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
    """Cleanup and retention of the project cache: every interval (and first a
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


def secret_env(name: str, env: Mapping[str, str]) -> str:
    """A secret from the variable or from the file that <name>_FILE names (a container platform's mounted secret),
    without the line break at its end, as the API reads its own (settings.py there). Without either, the worker
    can't start."""
    value, path = env.get(name), env.get(f"{name}_FILE")
    if value and path:
        raise SystemExit(f"{name} and {name}_FILE are both set")
    if path:
        try:
            value = Path(path).read_text().rstrip("\r\n")
        except (OSError, UnicodeDecodeError) as e:
            raise SystemExit(f"{name}_FILE: {e}") from None
        if not value:
            raise SystemExit(f"{name}_FILE: {path} is empty")
    if not value:
        raise SystemExit(f"{name} is not set")
    return value


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    env = os.environ
    telemetry.setup("glodrik-worker", version(), env.get("GLODRIK_WORKER_NAME") or socket.gethostname())
    prefix = env.get("GLODRIK_VALKEY_PREFIX", "glodrik")
    valkey_url = secret_env("GLODRIK_VALKEY_URL", env)
    worker = Worker(
        Api(env["GLODRIK_API_URL"], secret_env("GLODRIK_WORKER_TOKEN", env)),
        valkeyurl.connect(valkey_url),
        prefix,
        # Stable across restarts: the API knows the worker, its copies and its queue by this name.
        env.get("GLODRIK_WORKER_NAME") or socket.gethostname(),
        env.get("GLODRIK_WORKER_JOBS", "all"),
        env,
    )
    if containers.kubernetes():
        from . import kube

        kube.remove_leftovers()
    # The worker's figures for the API's metrics store go through Valkey (metricpoints.py, the API's metrics_store.py).
    metrics_stream = f"{prefix}:metrics"
    telemetry.watch_disk(projects.cache_root())
    metricpoints.set_sink(
        lambda batch: worker.v.xadd(metrics_stream, {"batch": json.dumps(batch)}, maxlen=200_000, approximate=True)
    )
    copier = maker = None
    if worker.role == "playbooks" and not worker.zone:  # a worker in a zone gets each commit from the API
        copier = Copier(worker, valkeyurl.connect(valkey_url), prefix)
        copier.request_all()  # everything, at start
    if worker.role in LIBRARY_ROLES and not worker.zone:  # it syncs projects: it makes their archives for the others
        maker = archives.Maker(runner.EE_UID, worker.api.put_project_archive)
        maker.start()
    inspector = Inspector(worker) if worker.role in images_roles() else None
    # Variable previews run in a template's EE, so on the workers that run playbooks.
    previewer = Previewer(worker, valkeyurl.connect(valkey_url)) if worker.role in images_roles() else None
    heartbeat = Heartbeat(worker, copier, inspector, maker=maker)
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
        log.info("stopping after the running jobs")
        worker.stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info(
        "worker %s (%s) waiting for jobs: %d at a time; library jobs: %d at a time, %d versions each at once",
        worker.name,
        worker.role,
        worker.capacity.jobs,
        worker.library.jobs,
        worker.library.threads,
    )
    worker.serve()
