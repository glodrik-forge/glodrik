# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""System tests: backend, queue, worker, broker and EE together, without real hosts (README.md).

Starts the backend and a worker as processes from this repo's directories (their
.venv must exist), with a throwaway database and their own Valkey prefix on
the dev services (dev/dev.py up). Jobs run in Glodrik's management EE, built
from management-ee/, unless GLODRIK_EE names another image.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

HERE = Path(__file__).parent
# The tests' own tools first (ansible-playbook from requirements.txt), also for the processes they start.
os.environ["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"
REPOS = HERE.parents[1]
API = REPOS / "api"
sys.path.insert(0, str(API / "tests"))
from otlp import Receiver  # noqa: E402 - the API's tests' OTLP receiver

WORKER = REPOS / "worker"
BROKER = REPOS / "broker"
STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
# Glodrik's management EE (management-ee/), for syncs and extracting commits; the jobs' EE too, unless GLODRIK_EE
# names another image.
MANAGEMENT_EE = "localhost/glodrik-management-ee:test"
EE = os.environ.get("GLODRIK_EE", MANAGEMENT_EE)
# An EE image a worker can pull from a registry (test_environments.py's pull policy "always"); without one that test
# is skipped.
PULL_EE = os.environ.get("GLODRIK_PULL_EE")


def dev_env() -> dict[str, str]:
    path = STATE / "glodrik-dev" / "env"
    if not path.exists():
        pytest.exit(f"{path} not found: run dev/dev.py up first", returncode=2)
    return dict(line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


ADMIN = "admin"


def user_ca(tmp_path_factory) -> Path:
    """The CA gateway certificates are signed with: the lab's, if there is one (its gateway trusts it), else a
    throwaway one."""
    lab = STATE / "glodrik-lab" / "ca" / "user_ca"
    if lab.exists():
        return lab
    key = tmp_path_factory.mktemp("ca") / "user_ca"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "glodrik-test-ca", "-f", str(key)], check=True)
    return key


def sign_in(url: str, username: str, password: str) -> str:
    """A new session's token."""
    req = urllib.request.Request(
        f"{url}/api/session",
        method="POST",
        data=json.dumps({"username": username, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["token"]


@pytest.fixture(scope="session")
def stack(tmp_path_factory):
    env = dev_env()
    db = f"glodrik_sys_{uuid.uuid4().hex[:8]}"
    psql = ["podman", "exec", "glodrik-dev-postgres", "psql", "-q", "-U", "glodrik", "-d", "glodrik", "-c"]
    subprocess.run([*psql, f'CREATE DATABASE "{db}"'], check=True, capture_output=True)
    port, rsync_port, ui_port = free_port(), free_port(), free_port()
    otlp = Receiver()  # test_telemetry.py sets it as the settings page's OpenTelemetry endpoint
    env.update(
        {
            "OTEL_METRIC_EXPORT_INTERVAL": "2000",
            "GLODRIK_METRICS_INTERVAL": "2",  # the metrics store's points every 2 s instead of 15
            "OTEL_BSP_SCHEDULE_DELAY": "500",
            "OTEL_BLRP_SCHEDULE_DELAY": "500",
            "GLODRIK_DATABASE_URL": env["GLODRIK_DATABASE_URL"].rsplit("/", 1)[0] + f"/{db}",
            "GLODRIK_VALKEY_PREFIX": f"glodrik-sys-{uuid.uuid4().hex[:8]}",
            "GLODRIK_API_URL": f"http://127.0.0.1:{port}",
            # Where test_ui.py serves the UI: single sign-on sends the browser back there.
            "GLODRIK_URL": f"http://127.0.0.1:{ui_port}",
            # The backend signs gateway certificates; the worker gets no CA.
            "GLODRIK_CA_KEY": str(user_ca(tmp_path_factory)),
            "GLODRIK_BROKER_IMAGE": "localhost/glodrik-broker:latest",
            "GLODRIK_WORKER_NAME": "system-test",
            # Git projects: syncs run in the management EE; the worker's clones go to a throwaway directory.
            "GLODRIK_MANAGEMENT_EE": MANAGEMENT_EE,
            "GLODRIK_PROJECT_CACHE": str(tmp_path_factory.mktemp("project-cache")),
            # Where other workers copy those clones from: test_projects.py serves them over SSH on this port.
            "GLODRIK_PROJECT_SOURCE": f"ssh://glodrik@127.0.0.1:{rsync_port}/",
        }
    )
    full_env = {**os.environ, **env}
    subprocess.run(
        ["podman", "build", "-q", "-t", MANAGEMENT_EE, str(REPOS / "management-ee")], check=True, capture_output=True
    )
    subprocess.run(
        ["podman", "build", "-q", "-t", "localhost/glodrik-broker:latest", str(BROKER)], check=True, capture_output=True
    )
    subprocess.run(
        [str(API / ".venv/bin/alembic"), "upgrade", "head"], cwd=API, env=full_env, check=True, capture_output=True
    )
    # The first admin, as in a deployment; GLODRIK_ADMIN_PASSWORD comes from the dev env file.
    subprocess.run(
        [str(API / ".venv/bin/python"), "-m", "glodrik_api", "ensure-admin", ADMIN],
        env=full_env,
        check=True,
        capture_output=True,
    )

    logs = tmp_path_factory.mktemp("logs")
    api_log, worker_log = (logs / "api.log").open("w"), (logs / "worker.log").open("w")
    api = subprocess.Popen(
        [str(API / ".venv/bin/python"), "-m", "glodrik_api", "--port", str(port)],
        env=full_env,
        stdout=api_log,
        stderr=subprocess.STDOUT,
    )
    worker = subprocess.Popen(
        [str(WORKER / ".venv/bin/python"), "-m", "glodrik_worker", "serve"],
        env=full_env,
        stdout=worker_log,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                urllib.request.urlopen(f"{env['GLODRIK_API_URL']}/api/health", timeout=2)
                break
            except OSError:
                if time.monotonic() > deadline or api.poll() is not None:
                    raise RuntimeError(f"API did not start:\n{(logs / 'api.log').read_text()}") from None
                time.sleep(0.3)
        token = sign_in(env["GLODRIK_API_URL"], ADMIN, env["GLODRIK_ADMIN_PASSWORD"])
        yield {
            "url": env["GLODRIK_API_URL"],
            "token": token,
            "password": env["GLODRIK_ADMIN_PASSWORD"],
            "logs": logs,
            "db": db,
            "project_cache": Path(env["GLODRIK_PROJECT_CACHE"]),
            "worker": worker,
            "env": full_env,
            "rsync_port": rsync_port,
            "ui_port": ui_port,
            "otlp": otlp,
        }
    finally:
        otlp.close()
        for proc in (worker, api):
            proc.terminate()
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                proc.kill()
        subprocess.run([*psql, f'DROP DATABASE "{db}" WITH (FORCE)'], capture_output=True)
        prefix = env["GLODRIK_VALKEY_PREFIX"]
        subprocess.run(
            [
                "podman",
                "exec",
                "glodrik-dev-valkey",
                "valkey-cli",
                "--no-auth-warning",
                "-a",
                env["GLODRIK_VALKEY_URL"].split(":")[2].split("@")[0],
                "del",
                f"{prefix}:jobs",
                f"{prefix}:syncs",
                f"{prefix}:synced",
                f"{prefix}:events",
            ],
            capture_output=True,
        )


OWNED = ("/credentials", "/gateways", "/inventories", "/projects", "/execution-environments")


class Client:
    def __init__(self, stack):
        self.url, self.token, self.logs, self.db = stack["url"], stack["token"], stack["logs"], stack["db"]
        self.project_cache = stack["project_cache"]
        self.worker, self.env, self.rsync_port = stack["worker"], stack["env"], stack["rsync_port"]
        self.username, self.password = ADMIN, stack["password"]

    @property
    def team(self) -> dict:
        """The team "Default" of the organization "Default", which the API's migrations create."""
        if not hasattr(self, "_team"):
            org = next(o for o in self._raw("GET", "/organizations") if o["name"] == "Default")
            self._team = next(t for t in self._raw("GET", f"/teams?organization={org['id']}") if t["name"] == "Default")
        return self._team

    def ee(self, image: str = EE) -> str:
        """An execution environment of the organization "Default" with the image (one per image, so the CLI can
        name it by its image): every member may use it. Pulled if a worker lacks it."""
        org = self.team["organization_id"]
        found = [
            e
            for e in self._raw("GET", f"/execution-environments?organization={org}")
            if e["image"] == image and e["team_id"] is None
        ]
        if found:
            return found[0]["id"]
        return self._raw(
            "POST",
            "/execution-environments",
            {"name": f"ee-{uuid.uuid4().hex[:6]}", "image": image, "organization_id": org},
        )["id"]

    def call(self, method, path, body=None):
        """Objects are created in the team "Default" unless the body names an owner."""
        if (
            method == "POST"
            and isinstance(body, dict)
            and "team_id" not in body
            and "organization_id" not in body
            and (
                path in OWNED
                or (path == "/folders" and not body.get("parent_id"))
                or (path == "/templates" and not body.get("folder_id"))
            )
        ):
            body = {**body, "team_id": self.team["id"]}
        return self._raw(method, path, body)

    def _raw(self, method, path, body=None):
        req = urllib.request.Request(
            f"{self.url}/api{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            raise AssertionError(f"{method} {path}: {e.code} {e.read().decode()}") from None

    def stream(self, path, timeout=60) -> str:
        req = urllib.request.Request(f"{self.url}/api{path}", headers={"Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode()

    def wait_finished(self, job_id, timeout=300) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.call("GET", f"/jobs/{job_id}")
            if job["status"] in ("successful", "failed", "error", "canceled"):
                return job
            time.sleep(1)
        raise AssertionError(
            f"job {job_id} not finished; worker log:\n{(self.logs / 'worker.log').read_text()[-3000:]}"
        )


@pytest.fixture(scope="session")
def api(stack) -> Client:
    return Client(stack)
