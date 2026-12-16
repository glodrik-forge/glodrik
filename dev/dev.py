#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik development services: PostgreSQL, Valkey and Keycloak as rootless containers.

    dev/dev.py up      start them (creates secrets on first run); --no-sso without Keycloak, for CI jobs
                       that don't sign in through it
    dev/dev.py app     start the backend (after migrations and ensure-admin), the worker and the UI's
                       dev server (http://127.0.0.1:5173) in the background; --stop stops them
    dev/dev.py down    stop the app and remove the containers; --data also removes the volumes and secrets
    dev/dev.py env     print the settings for the backend and worker, for `eval` or an env file
    dev/dev.py status  containers and app processes

Ports are published on 127.0.0.1 only. Rootless containers, including job
EEs, can't reach the host's loopback by default, so jobs can't reach them.
PostgreSQL is on the podman network "glodrik-dev".

The env file also holds GLODRIK_ADMIN_PASSWORD, for Glodrik's first admin
"admin" (python -m glodrik_api ensure-admin admin), and GLODRIK_DEMO_PASSWORD
for demo users (Keycloak's below, and any a seed script creates).

The app's processes run from this repo's directories (api/ and worker/ need their .venv,
frontend/ its node_modules) with the env file's settings; their logs go to
~/.local/state/glodrik-dev/logs. They are found by command line and working directory, so ones started by
hand count as running too.

Keycloak (http://127.0.0.1:8180, its admin "admin" with GLODRIK_KEYCLOAK_ADMIN_PASSWORD) has the realm
"glodrik" for single sign-on, imported at its start from keycloak_realm() below: the client "glodrik", the
groups glodrik-admins, linux-ops and developers, and the users kim (glodrik-admins), lee (linux-ops) and
noa (developers), all with GLODRIK_DEMO_PASSWORD. The env file turns signing in through it on
(GLODRIK_OIDC_*). Keycloak keeps nothing: a new container imports the realm again, so `down` and `up`
reset it. The realm is described in the docs' guides/keycloak.md.

State (secrets, env file, logs) lives in ~/.local/state/glodrik-dev.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "glodrik-dev"
LAB_STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "glodrik-lab"

POSTGRES_IMAGE = "quay.io/hummingbird/postgresql:19"
VALKEY_IMAGE = "quay.io/hummingbird/valkey:9"
KEYCLOAK_IMAGE = "quay.io/keycloak/keycloak:26.8"  # the official image: there's no Hummingbird one
KEYCLOAK_PORT = 8180
KEYCLOAK_URL = f"http://127.0.0.1:{KEYCLOAK_PORT}"
REALM = "glodrik"
# username -> (first name, last name, Keycloak group)
KEYCLOAK_USERS = {
    "kim": ("Kim", "Admin", "glodrik-admins"),
    "lee": ("Lee", "Ops", "linux-ops"),
    "noa": ("Noa", "Dev", "developers"),
}
PG_PORT = 55432
VALKEY_PORT = 56379
PG_VOLUME = "glodrik-dev-postgres"
NETWORK = "glodrik-dev"
CONTAINERS = ("glodrik-dev-postgres", "glodrik-dev-valkey", "glodrik-dev-keycloak")
REPOS = Path(__file__).resolve().parents[1]
LOGS = STATE / "logs"
API_HEALTH = "http://127.0.0.1:8000/api/health"
UI_URL = "http://127.0.0.1:5173/"
MANAGEMENT_EE = "localhost/glodrik-management-ee:dev"
# The app's processes: name, repository, command, and what identifies it in /proc (all must be in the
# command line, and its working directory must be the repository).
APP = (
    ("api", "api", [".venv/bin/python", "-m", "glodrik_api"], ("-m", "glodrik_api")),
    ("worker", "worker", [".venv/bin/python", "-m", "glodrik_worker", "serve"], ("glodrik_worker", "serve")),
    ("ui", "frontend", ["npm", "run", "dev"], ("vite",)),
)


def log(msg: str) -> None:
    print(f"dev: {msg}", file=sys.stderr, flush=True)


def podman(*args: str, check: bool = True, capture: bool = True):
    return subprocess.run(["podman", *args], check=check, text=True, capture_output=capture)


def running(name: str) -> bool:
    r = podman("inspect", "--format", "{{.State.Running}}", name, check=False)
    return r.stdout.strip() == "true"


def secrets_file() -> dict:
    """The dev secrets; ones added in later versions are created on the next run."""
    path = STATE / "secrets.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    wanted = {
        "postgres_password": lambda: secrets.token_urlsafe(24),
        "valkey_password": lambda: secrets.token_urlsafe(24),
        "admin_password": lambda: secrets.token_urlsafe(18),
        "demo_password": lambda: secrets.token_urlsafe(12),
        "worker_token": lambda: secrets.token_urlsafe(32),
        "keycloak_admin_password": lambda: secrets.token_urlsafe(18),
        "oidc_client_secret": lambda: secrets.token_urlsafe(32),
        # 32 random bytes for AES-256-GCM credential encryption.
        "secret_key": lambda: base64.b64encode(secrets.token_bytes(32)).decode(),
    }
    missing = {k: make() for k, make in wanted.items() if k not in data}
    if missing:
        STATE.mkdir(parents=True, exist_ok=True)
        STATE.chmod(0o700)
        data |= missing
        path.write_text(json.dumps(data, indent=2) + "\n")
        path.chmod(0o600)
    return data


def on_network(name: str) -> bool:
    r = podman("inspect", "--format", "{{json .NetworkSettings.Networks}}", name, check=False)
    return r.returncode == 0 and NETWORK in (json.loads(r.stdout or "null") or {})


SSO_KEYS = ("GLODRIK_OIDC_", "GLODRIK_KEYCLOAK_")


def env(s: dict, sso: bool = True) -> dict[str, str]:
    out = {
        "GLODRIK_DATABASE_URL": f"postgresql+psycopg://glodrik:{s['postgres_password']}@127.0.0.1:{PG_PORT}/glodrik",
        "GLODRIK_VALKEY_URL": f"redis://:{s['valkey_password']}@127.0.0.1:{VALKEY_PORT}/0",
        "GLODRIK_ADMIN_PASSWORD": s["admin_password"],
        "GLODRIK_DEMO_PASSWORD": s["demo_password"],
        "GLODRIK_WORKER_TOKEN": s["worker_token"],
        "GLODRIK_SECRET_KEY": s["secret_key"],
        "GLODRIK_API_URL": "http://127.0.0.1:8000",
        # Not the machine's names: they show in the UI, and in screenshots (dev/showcase.py).
        "GLODRIK_API_NAME": "api-1",
        "GLODRIK_WORKER_NAME": "worker-1",
        # Glodrik's address as users open it: links in notification mails.
        "GLODRIK_URL": UI_URL.rstrip("/"),
        # Project and inventory syncs: Glodrik's management EE, built from management-ee/ by `app`.
        "GLODRIK_MANAGEMENT_EE": os.environ.get("GLODRIK_MANAGEMENT_EE", MANAGEMENT_EE),
        # Single sign-on through the dev Keycloak (docs: guides/keycloak.md).
        "GLODRIK_OIDC_ISSUER": f"{KEYCLOAK_URL}/realms/{REALM}",
        "GLODRIK_OIDC_CLIENT_ID": "glodrik",
        "GLODRIK_OIDC_CLIENT_SECRET": s["oidc_client_secret"],
        "GLODRIK_OIDC_NAME": "Keycloak",  # no spaces: the env file is sourced by shells too
        "GLODRIK_OIDC_ADMIN_GROUPS": "glodrik-admins",
        "GLODRIK_KEYCLOAK_ADMIN_PASSWORD": s["keycloak_admin_password"],
        # The Library's collection tarballs (docs: design/library.md#storage).
        "GLODRIK_LIBRARY_DIR": str(STATE / "library"),
    }
    ca = LAB_STATE / "ca" / "user_ca"
    if ca.exists():
        out["GLODRIK_CA_KEY"] = str(ca)
    if collection := collection_dir():
        out["GLODRIK_COLLECTION_DIR"] = str(collection)
    return out if sso else {k: v for k, v in out.items() if not k.startswith(SSO_KEYS)}


def collection_dir() -> Path | None:
    """The glodrik.report collection the API serves: a checkout of its repository next to this one (to work on
    it), else the version api/Containerfile pins, fetched once. None if that fails (offline): then none is served."""
    sibling = REPOS.parent / "ansible-collection-glodrik.report"
    if (sibling / "galaxy.yml").exists():
        return sibling
    pins = dict(re.findall(r"(?m)^ARG (COLLECTION_\w+)=(\S+)$", (REPOS / "api/Containerfile").read_text()))
    path = STATE / "collection" / pins["COLLECTION_COMMIT"]
    if (path / "galaxy.yml").exists():
        return path
    log(f"fetching the glodrik.report collection {pins['COLLECTION_VERSION']}")
    tmp = path.with_name(path.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    git = ["git", "-C", str(tmp)]
    for cmd in (
        ["git", "init", "-q", str(tmp)],
        [*git, "fetch", "-q", "--depth", "1", pins["COLLECTION_REPOSITORY"], pins["COLLECTION_COMMIT"]],
        [*git, "checkout", "-q", "FETCH_HEAD"],
    ):
        if subprocess.run(cmd, capture_output=True, text=True).returncode != 0:
            log("couldn't fetch the collection: the API serves none")
            return None
    shutil.rmtree(tmp / ".git")
    tmp.rename(path)
    return path


def keycloak_realm(s: dict) -> dict:
    """The realm "glodrik" as Keycloak imports it, set up as guides/keycloak.md describes."""
    return {
        "realm": REALM,
        "enabled": True,
        "displayName": "Glodrik (dev)",
        "sslRequired": "none",  # http on 127.0.0.1 only; never in production
        "groups": [{"name": g} for g in sorted({u[2] for u in KEYCLOAK_USERS.values()})],
        "users": [
            {
                "username": name,
                "enabled": True,
                "firstName": first,
                "lastName": last,
                "email": f"{name}@example.com",
                "emailVerified": True,
                "groups": [f"/{group}"],
                "credentials": [{"type": "password", "value": s["demo_password"], "temporary": False}],
            }
            for name, (first, last, group) in KEYCLOAK_USERS.items()
        ],
        "clients": [
            {
                "clientId": "glodrik",
                "name": "Glodrik",
                "enabled": True,
                "protocol": "openid-connect",
                "publicClient": False,
                "clientAuthenticatorType": "client-secret",
                "secret": s["oidc_client_secret"],
                "standardFlowEnabled": True,
                "implicitFlowEnabled": False,
                "directAccessGrantsEnabled": False,
                "serviceAccountsEnabled": False,
                # The dev UI, and the system tests' UI on any port of 127.0.0.1.
                "redirectUris": [f"{UI_URL}api/oidc/callback", "http://127.0.0.1*"],
                "webOrigins": [],
                "attributes": {"pkce.code.challenge.method": "S256"},
                "protocolMappers": [
                    {
                        "name": "groups",
                        "protocol": "openid-connect",
                        "protocolMapper": "oidc-group-membership-mapper",
                        "config": {
                            "claim.name": "groups",
                            "full.path": "false",
                            "id.token.claim": "true",
                            "access.token.claim": "false",
                            "userinfo.token.claim": "true",
                            "introspection.token.claim": "false",
                        },
                    }
                ],
            }
        ],
    }


def start_keycloak(s: dict) -> None:
    if running("glodrik-dev-keycloak"):
        return
    podman("rm", "-f", "glodrik-dev-keycloak", check=False)
    realm = STATE / "keycloak" / f"{REALM}-realm.json"
    realm.parent.mkdir(parents=True, exist_ok=True)
    realm.parent.chmod(0o700)
    realm.write_text(json.dumps(keycloak_realm(s), indent=2) + "\n")
    realm.chmod(0o644)  # Keycloak runs as another user in the container; the directory keeps others out
    log("starting Keycloak")
    podman(
        "run",
        "-d",
        "--name",
        "glodrik-dev-keycloak",
        "-p",
        f"127.0.0.1:{KEYCLOAK_PORT}:8080",
        "-v",
        f"{realm}:/opt/keycloak/data/import/{REALM}-realm.json:ro,Z",
        "-e",
        "KC_BOOTSTRAP_ADMIN_USERNAME=admin",
        "-e",
        f"KC_BOOTSTRAP_ADMIN_PASSWORD={s['keycloak_admin_password']}",
        "-e",
        f"KC_HOSTNAME={KEYCLOAK_URL}",
        KEYCLOAK_IMAGE,
        "start-dev",
        "--import-realm",
    )


def write_env_file(s: dict, sso: bool = True) -> Path:
    path = STATE / "env"
    path.write_text("".join(f"{k}={v}\n" for k, v in env(s, sso).items()))
    path.chmod(0o600)
    return path


def cmd_up(args) -> None:
    s = secrets_file()
    if podman("network", "exists", NETWORK, check=False).returncode != 0:
        podman("network", "create", NETWORK)
    if not (running("glodrik-dev-postgres") and on_network("glodrik-dev-postgres")):
        podman("rm", "-f", "-t", "5", "glodrik-dev-postgres", check=False)
        log("starting PostgreSQL")
        podman(
            "run",
            "-d",
            "--name",
            "glodrik-dev-postgres",
            "--network",
            NETWORK,
            "-p",
            f"127.0.0.1:{PG_PORT}:5432",
            "-v",
            f"{PG_VOLUME}:/var/lib/postgresql/data:Z",
            "-e",
            "POSTGRES_USER=glodrik",
            "-e",
            f"POSTGRES_PASSWORD={s['postgres_password']}",
            "-e",
            "POSTGRES_DB=glodrik",
            POSTGRES_IMAGE,
        )
    if not running("glodrik-dev-valkey"):
        podman("rm", "-f", "glodrik-dev-valkey", check=False)
        log("starting Valkey")
        podman(
            "run",
            "-d",
            "--name",
            "glodrik-dev-valkey",
            "-p",
            f"127.0.0.1:{VALKEY_PORT}:6379",
            VALKEY_IMAGE,
            "--requirepass",
            s["valkey_password"],
            "--save",
            "",
            "--appendonly",
            "no",
        )
    if args.sso:
        start_keycloak(s)
    else:  # one from an earlier `up` would keep running with settings the env file no longer has
        podman("rm", "-f", "-t", "5", "glodrik-dev-keycloak", check=False)

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        r = podman("exec", "glodrik-dev-postgres", "pg_isready", "-U", "glodrik", "-d", "glodrik", check=False)
        if r.returncode == 0:
            break
        time.sleep(0.5)
    else:
        sys.exit("dev: PostgreSQL did not become ready")
    if args.sso:
        wait_for(f"{KEYCLOAK_URL}/realms/{REALM}/.well-known/openid-configuration", "Keycloak", 180)
    path = write_env_file(s, args.sso)
    log(f"up. Settings: {path}  (use: set -a; . {path}; set +a)")


def app_pids(repo: str, marks: tuple[str, ...]) -> list[int]:
    """Processes of ours running from repo whose command line has all of marks."""
    pids = []
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit() or int(proc.name) == os.getpid():
            continue
        try:
            argv = (proc / "cmdline").read_bytes().decode(errors="replace").split("\0")
            cwd = os.readlink(proc / "cwd")
        except OSError:  # gone, or not ours
            continue
        if cwd == str(REPOS / repo) and all(any(m == a or m in Path(a).name for a in argv) for m in marks):
            pids.append(int(proc.name))
    return sorted(pids)


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2):  # noqa: S310
            return True
    except OSError:
        return False


def wait_for(url: str, what: str, seconds: float = 60) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if answers(url):
            return
        time.sleep(0.5)
    sys.exit(f"dev: {what} didn't answer within {seconds:.0f} s, see {LOGS}")


def refresh_install(repo: str) -> None:
    """Reinstalls the repo's editable package if its installed version isn't its pyproject.toml's (after a release
    or a switch of branches): the API gives work only to workers of its own version."""
    cwd = REPOS / repo
    wanted = re.search(r'(?m)^version = "([^"]+)"$', (cwd / "pyproject.toml").read_text())
    r = subprocess.run(
        [".venv/bin/python", "-c", f"from importlib import metadata; print(metadata.version('glodrik-{repo}'))"],
        cwd=cwd,
        text=True,
        capture_output=True,
    )
    if wanted is None or r.stdout.strip() == wanted[1]:
        return
    log(f"reinstalling {repo} as version {wanted[1]}")
    r = subprocess.run(
        [".venv/bin/pip", "install", "-q", "--no-deps", "-e", "."], cwd=cwd, text=True, capture_output=True
    )
    if r.returncode != 0:
        sys.exit(f"dev: reinstalling {repo} failed:\n{r.stdout}{r.stderr}")


def start_app() -> None:
    missing = [c for c in CONTAINERS if not running(c)]
    if missing:
        sys.exit(f"dev: not running: {', '.join(missing)}; run dev/dev.py up first")
    s = secrets_file()
    write_env_file(s)
    environ = {**os.environ, **env(s)}
    LOGS.mkdir(parents=True, exist_ok=True)
    if environ["GLODRIK_MANAGEMENT_EE"] == MANAGEMENT_EE:
        log(f"building {MANAGEMENT_EE}")
        r = subprocess.run(
            ["podman", "build", "-q", "-t", MANAGEMENT_EE, str(REPOS / "management-ee")], text=True, capture_output=True
        )
        if r.returncode != 0:
            sys.exit(f"dev: building the management EE failed:\n{r.stdout}{r.stderr}")
    for name, repo, argv, marks in APP:
        if pids := app_pids(repo, marks):
            log(f"{name} is running already (pid {', '.join(map(str, pids))})")
            continue
        cwd = REPOS / repo
        if name in ("api", "worker"):
            refresh_install(repo)
        if name == "api":
            log("migrating the database")
            for step in (
                [".venv/bin/alembic", "upgrade", "head"],
                [".venv/bin/python", "-m", "glodrik_api", "ensure-admin", "admin"],
            ):
                r = subprocess.run(step, cwd=cwd, env=environ, text=True, capture_output=True)
                if r.returncode != 0:
                    sys.exit(f"dev: {' '.join(step)} failed:\n{r.stdout}{r.stderr}")
        log(f"starting {name} (log: {LOGS / (name + '.log')})")
        with open(LOGS / f"{name}.log", "a") as out:
            subprocess.Popen(
                argv,
                cwd=cwd,
                env=environ,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        if name == "api":
            wait_for(API_HEALTH, "the API")  # the worker registers with it right away
    wait_for(UI_URL, "the UI's dev server")
    log(f"app up: {UI_URL} (admin, GLODRIK_ADMIN_PASSWORD from {STATE / 'env'})")


def stop_app() -> None:
    for name, repo, _argv, marks in reversed(APP):
        pids = app_pids(repo, marks)
        if not pids:
            continue
        log(f"stopping {name}")
        for pid in pids:
            try:  # its session too: npm's vite, the API's threads
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 10
        while app_pids(repo, marks) and time.monotonic() < deadline:
            time.sleep(0.2)
        for pid in app_pids(repo, marks):
            os.kill(pid, signal.SIGKILL)


def cmd_app(args) -> None:
    if args.stop:
        stop_app()
    else:
        start_app()


def cmd_down(args) -> None:
    stop_app()
    for name in CONTAINERS:
        podman("rm", "-f", "-t", "5", name, check=False)
    if args.data:
        podman("volume", "rm", "-f", PG_VOLUME, check=False)
        podman("network", "rm", "-f", NETWORK, check=False)
        shutil.rmtree(STATE, ignore_errors=True)
        log("removed volumes, network and secrets")


def cmd_env(_args) -> None:
    for k, v in env(secrets_file()).items():
        print(f"export {k}='{v}'")


def cmd_status(_args) -> None:
    for name in CONTAINERS:
        print(f"{name:22} {'running' if running(name) else 'stopped'}")
    for name, repo, _argv, marks in APP:
        pids = app_pids(repo, marks)
        print(f"{name:22} {'running (pid ' + ', '.join(map(str, pids)) + ')' if pids else 'stopped'}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(required=True)
    u = sub.add_parser("up")
    u.add_argument("--no-sso", dest="sso", action="store_false", help="without Keycloak and single sign-on")
    u.set_defaults(func=cmd_up)
    a = sub.add_parser("app")
    a.add_argument("--stop", action="store_true", help="stop the API, the worker and the UI's dev server")
    a.set_defaults(func=cmd_app)
    d = sub.add_parser("down")
    d.add_argument("--data", action="store_true", help="also remove the volumes and secrets")
    d.set_defaults(func=cmd_down)
    sub.add_parser("env").set_defaults(func=cmd_env)
    sub.add_parser("status").set_defaults(func=cmd_status)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
