#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik development services: PostgreSQL, Valkey and Keycloak (or authentik) as rootless containers.

    dev/dev.py up      start them (creates secrets on first run); --sso authentik with authentik instead of
                       Keycloak, --sso keycloak back; --no-sso without either, for CI jobs that don't sign in
                       through one; without these, the choice of the last `up` (Keycloak at first)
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

authentik (`up --sso authentik`, http://127.0.0.1:9180, its admin "akadmin" with
GLODRIK_AUTHENTIK_ADMIN_PASSWORD) takes Keycloak's place: the application and provider "glodrik", set up at its
start from authentik_blueprint() below, and users of the fictional company Acme in groups named like
dev/showcase.py's, which maps its groups to them: eva.lang (glodrik-admins), max.haas (linux-operators),
ida.wolf (web-admins) and ben.roth (security), all with GLODRIK_DEMO_PASSWORD. Its issuer ends in a slash, as
authentik's do. Its database "authentik" in the dev PostgreSQL is created anew at its start, so `down` and `up`
reset it too. `up` remembers the choice for the next `up`, `app`, `env` and `status`.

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
AUTHENTIK_IMAGE = "ghcr.io/goauthentik/server:2026.11"  # the official image: there's no Hummingbird one
AUTHENTIK_PORT = 9180
AUTHENTIK_URL = f"http://127.0.0.1:{AUTHENTIK_PORT}"
# username -> (name, authentik group): Acme's people, in groups named like dev/showcase.py's
AUTHENTIK_USERS = {
    "eva.lang": ("Eva Lang", "glodrik-admins"),
    "max.haas": ("Max Haas", "linux-operators"),
    "ida.wolf": ("Ida Wolf", "web-admins"),
    "ben.roth": ("Ben Roth", "security"),
}
AUTHENTIK_GROUPS = (
    "glodrik-admins",
    "linux-admins",
    "linux-operators",
    "windows-admins",
    "windows-operators",
    "web-admins",
    "web-operators",
    "dba",
    "security",
)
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
SERVICES = ("glodrik-dev-postgres", "glodrik-dev-valkey")
SSO_CONTAINERS = {
    "keycloak": ("glodrik-dev-keycloak",),
    "authentik": ("glodrik-dev-authentik", "glodrik-dev-authentik-worker"),
}
CONTAINERS = SERVICES + tuple(c for cs in SSO_CONTAINERS.values() for c in cs)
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
        "authentik_admin_password": lambda: secrets.token_urlsafe(18),
        "authentik_secret_key": lambda: secrets.token_urlsafe(48),
        "oidc_client_secret": lambda: secrets.token_urlsafe(32),
        "host_request_secret": lambda: secrets.token_urlsafe(32),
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


def sso_choice() -> str | None:
    """The single sign-on provider of the last `up`: keycloak, authentik or None."""
    path = STATE / "sso"
    choice = path.read_text().strip() if path.exists() else "keycloak"
    return choice if choice in SSO_CONTAINERS else None


def env(s: dict, sso: str | None) -> dict[str, str]:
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
        # The Library's collection tarballs.
        "GLODRIK_LIBRARY_DIR": str(STATE / "library"),
        # Host requests: no proxy here, so they go to the API itself, with the secret the proxy would add
        # (X-Glodrik-Host-Request-Secret) and, for client certificates, X-Glodrik-Client-Cert.
        "GLODRIK_HOST_REQUEST_SECRET": s["host_request_secret"],
        "GLODRIK_HOST_REQUEST_URL": "http://127.0.0.1:8000",
    }
    ca = LAB_STATE / "ca" / "user_ca"
    if ca.exists():
        out["GLODRIK_CA_KEY"] = str(ca)
    if collection := collection_dir():
        out["GLODRIK_COLLECTION_DIR"] = str(collection)
    if sso == "keycloak":  # docs: guides/keycloak.md
        out |= {
            "GLODRIK_OIDC_ISSUER": f"{KEYCLOAK_URL}/realms/{REALM}",
            "GLODRIK_OIDC_NAME": "Keycloak",  # no spaces: the env file is sourced by shells too
            "GLODRIK_KEYCLOAK_ADMIN_PASSWORD": s["keycloak_admin_password"],
        }
    elif sso == "authentik":
        out |= {
            "GLODRIK_OIDC_ISSUER": f"{AUTHENTIK_URL}/application/o/glodrik/",
            "GLODRIK_OIDC_NAME": "authentik",
            "GLODRIK_AUTHENTIK_ADMIN_PASSWORD": s["authentik_admin_password"],
        }
    if sso:
        out |= {
            "GLODRIK_OIDC_CLIENT_ID": "glodrik",
            "GLODRIK_OIDC_CLIENT_SECRET": s["oidc_client_secret"],
            "GLODRIK_OIDC_ADMIN_GROUPS": "glodrik-admins",
        }
    return out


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


def authentik_blueprint(s: dict) -> str:
    """The blueprint authentik applies at its start: groups, Acme's users, and the provider and application
    "glodrik" as an administrator would set them up, with groups in the profile scope's claims."""
    flow = "!Find [authentik_flows.flow, [slug, default-provider-{}]]"
    scope = "!Find [authentik_providers_oauth2.scopemapping, [managed, goauthentik.io/providers/oauth2/scope-{}]]"
    lines = ["version: 1", "metadata:", "  name: Glodrik dev", "entries:"]
    for g in AUTHENTIK_GROUPS:
        lines += ["  - model: authentik_core.group", f"    id: group-{g}", f"    identifiers: {{name: {g}}}"]
    for username, (name, group) in AUTHENTIK_USERS.items():
        lines += [
            "  - model: authentik_core.user",
            f"    identifiers: {{username: {username}}}",
            "    attrs:",
            f"      name: {name}",
            f"      email: {username}@acme.example",
            f"      password: {json.dumps(s['demo_password'])}",
            f"      groups: [!KeyOf group-{group}]",
        ]
    lines += [
        "  - model: authentik_providers_oauth2.oauth2provider",
        "    id: provider",
        "    identifiers: {name: glodrik}",
        "    attrs:",
        f"      authorization_flow: {flow.format('authorization-implicit-consent')}",
        f"      invalidation_flow: {flow.format('invalidation-flow')}",
        "      client_type: confidential",
        "      grant_types: [authorization_code]",  # empty allows none
        "      client_id: glodrik",
        f"      client_secret: {json.dumps(s['oidc_client_secret'])}",
        "      redirect_uris:",  # the dev UI, and the system tests' UI on any port of 127.0.0.1
        "        - {matching_mode: strict, url: '" + UI_URL + "api/oidc/callback'}",
        "        - {matching_mode: regex, url: 'http://127\\.0\\.0\\.1:[0-9]+/api/oidc/callback'}",
        "      signing_key: !Find [authentik_crypto.certificatekeypair, [name, authentik Self-signed Certificate]]",
        "      property_mappings:",
        *(f"        - {scope.format(x)}" for x in ("openid", "email", "profile")),
        "      sub_mode: hashed_user_id",
        "      issuer_mode: per_provider",
        "  - model: authentik_core.application",
        "    identifiers: {slug: glodrik}",
        "    attrs: {name: Glodrik, provider: !KeyOf provider}",
    ]
    return "\n".join(lines) + "\n"


def start_authentik(s: dict) -> None:
    names = SSO_CONTAINERS["authentik"]
    if all(running(n) for n in names):
        return
    for n in names:
        podman("rm", "-f", "-t", "5", n, check=False)
    for sql in ("DROP DATABASE IF EXISTS authentik WITH (FORCE)", "CREATE DATABASE authentik"):
        podman("exec", "glodrik-dev-postgres", "psql", "-q", "-U", "glodrik", "-d", "glodrik", "-c", sql)
    blueprint = STATE / "authentik" / "glodrik-dev.yaml"
    blueprint.parent.mkdir(parents=True, exist_ok=True)
    blueprint.parent.chmod(0o700)
    blueprint.write_text(authentik_blueprint(s))
    blueprint.chmod(0o644)  # authentik runs as another user in the container; the directory keeps others out
    log("starting authentik")
    settings = {
        "AUTHENTIK_SECRET_KEY": s["authentik_secret_key"],
        "AUTHENTIK_WEB__BASE_URL": AUTHENTIK_URL,
        "AUTHENTIK_POSTGRESQL__HOST": "glodrik-dev-postgres",
        "AUTHENTIK_POSTGRESQL__USER": "glodrik",
        "AUTHENTIK_POSTGRESQL__PASSWORD": s["postgres_password"],
        "AUTHENTIK_POSTGRESQL__NAME": "authentik",
        "AUTHENTIK_BOOTSTRAP_PASSWORD": s["authentik_admin_password"],
        "AUTHENTIK_BOOTSTRAP_EMAIL": "akadmin@acme.example",
        "AUTHENTIK_ERROR_REPORTING__ENABLED": "false",
        "AUTHENTIK_DISABLE_UPDATE_CHECK": "true",
        "AUTHENTIK_DISABLE_STARTUP_ANALYTICS": "true",
    }
    options = [x for k, v in settings.items() for x in ("-e", f"{k}={v}")]
    mount = ["-v", f"{blueprint}:/blueprints/custom/glodrik-dev.yaml:ro,z"]  # shared by both containers
    podman(
        "run",
        "-d",
        "--name",
        names[0],
        "--network",
        NETWORK,
        "-p",
        f"127.0.0.1:{AUTHENTIK_PORT}:9000",
        *options,
        *mount,
        AUTHENTIK_IMAGE,
        "server",
    )
    # The worker applies the blueprint; it starts once the server has migrated the database (they'd race).
    wait_for(f"{AUTHENTIK_URL}/-/health/ready/", "authentik", 300)
    podman("run", "-d", "--name", names[1], "--network", NETWORK, *options, *mount, AUTHENTIK_IMAGE, "worker")


def write_env_file(s: dict, sso: str | None) -> Path:
    path = STATE / "env"
    path.write_text("".join(f"{k}={v}\n" for k, v in env(s, sso).items()))
    path.chmod(0o600)
    return path


def cmd_up(args) -> None:
    if args.sso == "last":
        args.sso = sso_choice()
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
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        r = podman("exec", "glodrik-dev-postgres", "pg_isready", "-U", "glodrik", "-d", "glodrik", check=False)
        if r.returncode == 0:
            break
        time.sleep(0.5)
    else:
        sys.exit("dev: PostgreSQL did not become ready")
    for other, names in SSO_CONTAINERS.items():  # one from an earlier `up` would keep running with old settings
        if other != args.sso:
            for n in names:
                podman("rm", "-f", "-t", "5", n, check=False)
    if args.sso == "keycloak":
        start_keycloak(s)
        wait_for(f"{KEYCLOAK_URL}/realms/{REALM}/.well-known/openid-configuration", "Keycloak", 180)
    elif args.sso == "authentik":
        start_authentik(s)  # its first start migrates its database; the application exists once it's ready
        wait_for(f"{AUTHENTIK_URL}/application/o/glodrik/.well-known/openid-configuration", "authentik", 300)
    (STATE / "sso").write_text(f"{args.sso or 'none'}\n")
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
    sso = sso_choice()
    missing = [c for c in SERVICES + SSO_CONTAINERS.get(sso, ()) if not running(c)]
    if missing:
        sys.exit(f"dev: not running: {', '.join(missing)}; run dev/dev.py up first")
    s = secrets_file()
    write_env_file(s, sso)
    environ = {**os.environ, **env(s, sso)}
    LOGS.mkdir(parents=True, exist_ok=True)
    if environ["GLODRIK_MANAGEMENT_EE"] == MANAGEMENT_EE:
        log(f"building {MANAGEMENT_EE}")
        r = subprocess.run(
            ["podman", "build", "-q", "-t", MANAGEMENT_EE, "-f", "management-ee/Containerfile", "."],
            cwd=REPOS,
            text=True,
            capture_output=True,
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
    for k, v in env(secrets_file(), sso_choice()).items():
        print(f"export {k}='{v}'")


def cmd_status(_args) -> None:
    for name in SERVICES + SSO_CONTAINERS.get(sso_choice(), ()):
        print(f"{name:28} {'running' if running(name) else 'stopped'}")
    for name, repo, _argv, marks in APP:
        pids = app_pids(repo, marks)
        print(f"{name:28} {'running (pid ' + ', '.join(map(str, pids)) + ')' if pids else 'stopped'}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(required=True)
    u = sub.add_parser("up")
    u.add_argument("--sso", choices=tuple(SSO_CONTAINERS), default="last", help="the single sign-on provider")
    u.add_argument("--no-sso", dest="sso", action="store_const", const=None, help="without single sign-on")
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
