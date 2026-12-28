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
from urllib.parse import urlparse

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
FRONTEND = REPOS / "frontend"
FRONTEND_IMAGE = "localhost/glodrik-frontend:latest"
STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
# Glodrik's management EE (management-ee/), for syncs and extracting commits; the jobs' EE too, unless GLODRIK_EE
# names another image.
MANAGEMENT_EE = "localhost/glodrik-management-ee:test"
EE = os.environ.get("GLODRIK_EE", MANAGEMENT_EE)
# An EE image a worker can pull from a registry (test_environments.py's pull policy "always"); without one that test
# is skipped.
PULL_EE = os.environ.get("GLODRIK_PULL_EE")

# Set: the backend and the worker run in their images (api/ and worker/Containerfile) instead of as processes.
IN_IMAGES = bool(os.environ.get("GLODRIK_TEST_IMAGES"))
# Set: the images are built already, from this checkout (CI builds or loads them all at once): none is built here.
IMAGES_BUILT = bool(os.environ.get("GLODRIK_TEST_IMAGES_BUILT"))


def build_image(tag: str, *args: str, cwd: Path | None = None) -> None:
    """podman build -t tag args, unless the images are built already (then it must be there)."""
    if IMAGES_BUILT:
        if subprocess.run(["podman", "image", "exists", tag]).returncode != 0:
            pytest.exit(f"GLODRIK_TEST_IMAGES_BUILT is set, but {tag} isn't there", returncode=2)
        return
    subprocess.run(["podman", "build", "-q", "-t", tag, *args], cwd=cwd, check=True, capture_output=True)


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


# The worker's container as the installer's Quadlet runs it (glodrik_containers in
# install/ansible/roles/glodrik/defaults/main.yml): its own podman starts the jobs' containers, with its storage in a
# volume. Without SELinux's type for container engines: it can't read the checkout's files where they can't be
# relabeled (a shared folder), and CI has no SELinux.
WORKER_CONTAINER = [
    "--security-opt",
    "label=disable",
    "--security-opt",
    "unmask=ALL",
    "--device",
    "/dev/net/tun",
    "--tmpfs",
    "/run/user/65532:rw,mode=0700,U",
]


class Images:
    """The backend's and the worker's images, as a deployment on one host runs them. The worker gets the images
    built here (broker, management EE, the jobs' EE) loaded into its own podman's storage."""

    def __init__(self, env: dict[str, str], tmp: Path) -> None:
        for part in ("api", "worker"):
            build_image(f"localhost/glodrik-{part}:test", "-f", f"{part}/Containerfile", ".", cwd=REPOS)
        self.env_file = tmp / "images.env"
        own = dict(env)
        own.pop("GLODRIK_COLLECTION_DIR", None)  # the image's own, pinned version: that's what's tested here
        # The worker shares this machine's network here (the installer gives it its own): its podman keeps pasta's
        # default, 169.254.1.2 to this machine, instead of the image's --map-guest-addr none.
        self.conf = tmp / "containers-override.conf"
        self.conf.write_text('[network]\npasta_options = ["--map-guest-addr", "169.254.1.2"]\n')
        own["CONTAINERS_CONF_OVERRIDE"] = "/etc/glodrik/containers-override.conf"
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in own.items()))
        # The same paths as on the host, owned by this user: the tests' files (the worker's clones, the Library's
        # tarballs, keys) and the local projects.
        self.paths = [str(tmp.parent), str(HERE / "project")]
        self.worker = f"glodrik-test-worker-{uuid.uuid4().hex[:8]}"
        self.volume = self.worker
        built = dict.fromkeys([env["GLODRIK_BROKER_IMAGE"], MANAGEMENT_EE, EE])
        save = subprocess.Popen(["podman", "save", "-q", "-m", *built], stdout=subprocess.PIPE)
        load = self.command("worker", "podman", "load", "-q", stdin=True)
        try:
            subprocess.run(load, stdin=save.stdout, check=True, capture_output=True)
            assert save.wait() == 0
        except BaseException:
            self.remove()
            raise

    def command(self, part: str, *args: str, stdin: bool = False) -> list[str]:
        cmd = ["podman", "run", "--rm", *(["-i"] if stdin else []), "--network", "host"]
        cmd += ["--userns", "keep-id:uid=65532,gid=65532", "--env-file", str(self.env_file)]
        if part == "worker":
            cmd += [*WORKER_CONTAINER, "-v", f"{self.volume}:/var/lib/glodrik"]
            cmd += ["-v", f"{self.conf}:/etc/glodrik/containers-override.conf:ro"]
            cmd += ["--name", self.worker] if args[-1] == "serve" else []
            # The test servers listen on this machine: the address the jobs' pasta sends to it. Without this, the
            # worker's own /etc/hosts (from --network host: 127.0.0.1) would reach the jobs' containers.
            cmd += ["--add-host", "host.containers.internal:169.254.1.2"]
        else:
            cmd += ["--security-opt", "label=disable"]
        cmd += [a for path in self.paths for a in ("-v", f"{path}:{path}")]
        return [*cmd, f"localhost/glodrik-{part}:test", *args]

    def podman(self) -> list[str]:
        """The podman that runs the jobs' containers: the worker's."""
        return ["podman", "exec", self.worker, "podman"]

    def remove(self) -> None:
        subprocess.run(["podman", "volume", "rm", "-f", self.volume], capture_output=True)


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
            # Where the UI tests serve the UI: single sign-on sends the browser back there.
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
            # The Library's tarballs (test_library.py).
            "GLODRIK_LIBRARY_DIR": str(tmp_path_factory.mktemp("library")),
        }
    )
    full_env = {**os.environ, **env}
    build_image(MANAGEMENT_EE, "-f", "management-ee/Containerfile", ".", cwd=REPOS)
    build_image("localhost/glodrik-broker:latest", str(BROKER))
    images = Images(env, tmp_path_factory.mktemp("images")) if IN_IMAGES else None

    def command(part: str, *args: str) -> list[str]:
        if images is not None:
            return images.command(part, *args)
        return [str(REPOS / part / ".venv/bin" / args[0]), *args[1:]]

    subprocess.run(command("api", "alembic", "upgrade", "head"), cwd=API, env=full_env, check=True, capture_output=True)
    # The first admin, as in a deployment; GLODRIK_ADMIN_PASSWORD comes from the dev env file.
    subprocess.run(
        command("api", "python3.15", "-m", "glodrik_api", "ensure-admin", ADMIN),
        env=full_env,
        check=True,
        capture_output=True,
    )

    logs = tmp_path_factory.mktemp("logs")
    api_log, worker_log = (logs / "api.log").open("w"), (logs / "worker.log").open("w")
    api = subprocess.Popen(
        command("api", "python3.15", "-m", "glodrik_api", "--port", str(port)),
        env=full_env,
        stdout=api_log,
        stderr=subprocess.STDOUT,
    )
    worker = subprocess.Popen(
        command("worker", "python3.15", "-m", "glodrik_worker", "serve"),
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
            "podman": images.podman() if images is not None else ["podman"],
            "command": command,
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
        if images is not None:
            images.remove()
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
        self.podman = stack["podman"]  # the one the stack's worker runs the jobs' containers with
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


# The UI tests' (test_ui*.py): each file runs the frontend's image and a browser of its own.


@pytest.fixture(scope="module")
def ui_port(stack):
    return stack["ui_port"]  # the API's GLODRIK_URL


@pytest.fixture(scope="module")
def ui_name():
    """The frontend container's name and host name: what the topology shows for it."""
    return f"glodrik-ui-test-{uuid.uuid4().hex[:6]}"


@pytest.fixture(scope="module")
def ui_worker_port():
    """The frontend's port for workers on other machines."""
    return free_port()


@pytest.fixture(scope="module")
def ui(api, ui_port, ui_worker_port, ui_name, tmp_path_factory):
    """The frontend container on the host network, forwarding /api to the test API; its reporter every 2 s, through
    nginx's internal server on a free port."""
    build_image(FRONTEND_IMAGE, str(FRONTEND))
    port = ui_port
    internal = free_port()
    conf = tmp_path_factory.mktemp("nginx")
    (conf / "nginx.conf").write_text(
        (FRONTEND / "nginx" / "nginx.conf")
        .read_text()
        .replace("listen 8080;", f"listen 127.0.0.1:{port};")
        .replace("listen 127.0.0.1:8081;", f"listen 127.0.0.1:{internal};")
        .replace("listen 8082;", f"listen 127.0.0.1:{ui_worker_port};")
    )
    (conf / "api-upstream.conf").write_text(f"upstream glodrik_api {{ server 127.0.0.1:{urlparse(api.url).port}; }}\n")
    name = ui_name
    subprocess.run(
        [
            "podman",
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            "--hostname",
            name,
            "--network",
            "host",
            "-e",
            f"GLODRIK_FRONTEND_STATUS_URL=http://127.0.0.1:{internal}",
            "-e",
            "GLODRIK_METRICS_INTERVAL=2",
            "-v",
            f"{conf / 'nginx.conf'}:/etc/nginx/nginx.conf:ro,Z",
            "-v",
            f"{conf / 'api-upstream.conf'}:/etc/nginx/glodrik/api-upstream.conf:ro,Z",
            FRONTEND_IMAGE,
        ],
        check=True,
        capture_output=True,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(f"{url}/api/health", timeout=2)
                break
            except OSError:
                time.sleep(0.2)
        yield url
    finally:
        subprocess.run(["podman", "rm", "-f", "-t", "2", name], capture_output=True)


@pytest.fixture(scope="module")
def resources(api):
    """A team of its own, with an inventory and a project."""
    n = uuid.uuid4().hex[:6]
    team = api.call("POST", "/teams", {"organization_id": api.team["organization_id"], "name": f"UI {n}"})
    owner = {"team_id": team["id"]}
    inv = api.call("POST", "/inventories", {"name": f"ui-{n}", **owner})
    api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": "unused", "address": "192.0.2.1"})
    proj = api.call("POST", "/projects", {"name": f"ui-{n}", "path": str(HERE / "project"), **owner})
    return {
        "n": n,
        "team": team["name"],
        "inventory": inv["name"],
        "project": proj["name"],
        "team_id": team["id"],
        "inventory_id": inv["id"],
        "project_id": proj["id"],
    }


@pytest.fixture(scope="module")
def page(ui, api):
    """A browser page on the UI, one per test file; its console errors in page.problems."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()  # tabs: context.new_page()
        pg.set_default_timeout(15000)
        # Console errors (CSP violations among them) and uncaught exceptions. Failed
        # requests are left out: the tests cause a 401 and a 409 on purpose.
        pg.problems = []
        pg.on(
            "console",
            lambda m: (
                pg.problems.append(m.text)
                if m.type == "error" and not m.text.startswith("Failed to load resource")
                else None
            ),
        )
        pg.on("pageerror", lambda e: pg.problems.append(str(e)))
        pg.goto(ui)
        yield pg
        browser.close()
