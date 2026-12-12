#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fill the dev instance with two weeks of made-up use, for screenshots: dev/showcase.py [--days 14] [--yes].

DELETES ALL DATA of the dev instance (its database and its Valkey keys), then builds the fictional company
"Acme": teams Linux, Web and Database, their users and groups, credentials, gateways, two inventories (one
synced from NetBox), three git projects, templates in folders, schedules and notifiers, and runs their jobs
over the last --days days, as if Glodrik had been in use all that time. Run it again whenever you like: the
history always ends now, and the same seed gives the same story.

Everything goes through Glodrik's own code: the API runs in this process (like the API tests), the users sign
in and click through it, schedules run with routes.run_schedule, and a made-up worker with this machine's
name (the dev worker's) takes the jobs, sends their events and finishes them. Nothing is reachable: hosts,
git servers and NetBox exist only here, so the jobs' output, syncs and inventory are made up too. Afterwards,
the times are moved into the past: jobs, events, objects, sign-ins and the audit log (whose hash chain is
written again; the database refuses changes to it otherwise).

The dev app is stopped first and started again at the end. Users sign in with GLODRIK_DEMO_PASSWORD, admin
with GLODRIK_ADMIN_PASSWORD (both in ~/.local/state/glodrik-dev/env). Schedules stay on: what they start in
the dev instance later fails, as the hosts don't exist; run this script again before taking screenshots.

Runs with the API's virtualenv (api/.venv), and switches to it on its own.
"""

from __future__ import annotations

import argparse
import heapq
import json
import os
import random
import secrets
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Callable

REPO = Path(__file__).resolve().parents[1]
API_PYTHON = REPO / "api" / ".venv" / "bin" / "python"
if Path(sys.prefix).resolve() != (REPO / "api" / ".venv").resolve():
    if not API_PYTHON.exists():
        sys.exit(f"showcase: {API_PYTHON} not found: set up the API's virtualenv first (api/README.md)")
    os.execv(str(API_PYTHON), [str(API_PYTHON), __file__, *sys.argv[1:]])  # noqa: S606 - the API's own Python

STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "glodrik-dev"
WORKER = "worker-1"  # the dev worker's name (dev.py sets GLODRIK_WORKER_NAME)
TZ = "Europe/Vienna"
DOMAIN = "acme.example"
GIT = f"https://gitlab.{DOMAIN}/infra"

# --- the story ------------------------------------------------------------------------------------

# username: (name, team, role there, address the user works from)
USERS = {
    "anna.berger": ("Anna Berger", "Linux", "admin", "10.8.0.21"),
    "jonas.wagner": ("Jonas Wagner", "Linux", "operator", "10.8.0.34"),
    "lena.fischer": ("Lena Fischer", "Web", "admin", "10.8.0.17"),
    "tom.novak": ("Tom Novak", "Web", "operator", "10.8.0.52"),
    "david.huber": ("David Huber", "Database", "admin", "10.8.0.40"),
    "marco.rossi": ("Marco Rossi", None, "viewer", "10.8.0.63"),  # security, sees the whole organization
}
GROUPS = {  # name: (description, members, team or None for the organization, role)
    "linux-admins": ("Linux operations", ["anna.berger"], "Linux", "admin"),
    "linux-operators": ("Run the Linux team's templates", ["jonas.wagner"], "Linux", "operator"),
    "web-admins": ("Web platform", ["lena.fischer"], "Web", "admin"),
    "web-operators": ("Deploy the shop", ["tom.novak"], "Web", "operator"),
    "dba": ("Database administrators", ["david.huber"], "Database", "admin"),
    "security": ("Security team: reads everything", ["marco.rossi"], None, "viewer"),
}
AGENTS = [
    "Mozilla/5.0 (X11; Fedora; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Safari/605.1.15",
]

# Hosts as NetBox has them: name -> (address, role, site). web-07 comes on day 9, app-04 goes on day 12.
PRODUCTION = {
    **{f"web-0{i}": (f"10.20.1.{10 + i}", "web", "vie1" if i % 2 else "vie2") for i in range(1, 7)},
    **{f"app-0{i}": (f"10.20.2.{10 + i}", "app", "vie1" if i % 2 else "vie2") for i in range(1, 5)},
    "lb-01": ("10.20.0.11", "lb", "vie1"),
    "lb-02": ("10.20.0.12", "lb", "vie2"),
    "db-01": ("10.20.3.11", "db", "vie1"),
    "db-02": ("10.20.3.12", "db", "vie2"),
    "db-03": ("10.20.3.13", "db", "vie2"),
    "mon-01": ("10.20.4.11", "monitoring", "vie1"),
}
ADDED = ("web-07", ("10.20.1.17", "web", "vie1"))
REMOVED = "app-04"
STAGING = {  # name -> (address, groups)
    "web-stg-01": ("10.21.1.11", ["web"]),
    "web-stg-02": ("10.21.1.12", ["web"]),
    "app-stg-01": ("10.21.2.11", ["app"]),
    "db-stg-01": ("10.21.3.11", ["db"]),
}

# project: (team, description, playbooks: path -> (name, hosts, tags), roles, collections)
PROJECTS = {
    "linux-baseline": (
        "Linux",
        "Baseline, patching and CIS for every Linux server",
        {
            "baseline.yml": ("Baseline configuration", "all", ["sshd", "chrony", "packages", "motd"]),
            "patch.yml": ("Patch Linux servers", "all", ["updates", "reboot"]),
            "reboot.yml": ("Rolling reboot", "all", []),
            "users.yml": ("Manage local users", "all", ["users"]),
            "cis-audit.yml": ("CIS benchmark audit", "all", ["level1", "level2"]),
        },
        ["common", "sshd", "chrony", "users", "cis"],
        [("ansible.posix", "2.1.0"), ("community.general", "12.0.1")],
    ),
    "shop-deploy": (
        "Web",
        "Deploys the Acme shop (frontend and API)",
        {
            "deploy.yml": ("Deploy the shop", "web:app", ["frontend", "api"]),
            "rollback.yml": ("Roll back the shop", "web:app", []),
            "smoke-test.yml": ("Smoke test", "lb", []),
        },
        ["nginx", "shop"],
        [("community.general", "12.0.1")],
    ),
    "db-ops": (
        "Database",
        "PostgreSQL backups and maintenance",
        {
            "pg-backup.yml": ("PostgreSQL backup", "db", []),
            "pg-maintenance.yml": ("PostgreSQL maintenance", "db", ["vacuum", "reindex"]),
            "pg-failover-test.yml": ("Failover test", "db", []),
        },
        ["postgresql"],
        [("community.postgresql", "4.1.0")],
    ),
}

# What each playbook does: tasks (name, module, seconds per host (low, high), what happens).
# what: "ok", "changed", a probability of changed (0..1), "skip", "debug:<msg>", or a callable(host, run) -> str.
Task = tuple[str, str, tuple[float, float], object]
FACTS: Task = ("Gathering Facts", "ansible.builtin.gather_facts", (1.2, 3.5), "ok")
PLAYBOOKS: dict[str, list[Task]] = {
    "baseline.yml": [
        FACTS,
        ("common : Install base packages", "ansible.builtin.dnf", (2.0, 6.0), 0.08),
        ("common : Set the message of the day", "ansible.builtin.template", (0.4, 0.9), "ok"),
        ("sshd : Harden the SSH daemon", "ansible.builtin.template", (0.4, 1.0), 0.03),
        ("chrony : Configure time servers", "ansible.builtin.template", (0.3, 0.8), "ok"),
        ("chrony : Start chronyd", "ansible.builtin.systemd_service", (0.5, 1.2), "ok"),
        ("Make sure firewalld runs", "ansible.builtin.systemd_service", (0.5, 1.1), "ok"),
        ("sshd : Restart sshd", "ansible.builtin.systemd_service", (0.8, 1.5), "skip"),
    ],
    "patch.yml": [
        FACTS,
        ("Refresh the package cache", "ansible.builtin.dnf", (4.0, 12.0), "ok"),
        ("Apply all updates", "ansible.builtin.dnf", (45.0, 260.0), "changed"),
        ("Check whether a reboot is needed", "ansible.builtin.command", (0.6, 1.4), "ok"),
        ("Reboot", "ansible.builtin.reboot", (55.0, 140.0), "reboot"),
        ("Wait for the services", "ansible.builtin.wait_for", (1.0, 8.0), "ok"),
        ("Report the kernel", "ansible.builtin.debug", (0.0, 0.1), "kernel"),
    ],
    "reboot.yml": [
        FACTS,
        ("Reboot", "ansible.builtin.reboot", (55.0, 140.0), "changed"),
        ("Wait for the services", "ansible.builtin.wait_for", (1.0, 8.0), "ok"),
    ],
    "users.yml": [
        FACTS,
        ("users : Create the group ops", "ansible.builtin.group", (0.3, 0.7), "ok"),
        ("users : Manage the user", "ansible.builtin.user", (0.5, 1.2), "changed"),
        ("users : Set the authorized key", "ansible.posix.authorized_key", (0.4, 0.9), "changed"),
        ("users : Allow sudo", "community.general.sudoers", (0.3, 0.8), 0.5),
    ],
    "cis-audit.yml": [
        FACTS,
        ("cis : 1.1.1 Disable unused file systems", "ansible.builtin.command", (0.5, 1.5), "ok"),
        ("cis : 1.4.1 Bootloader password is set", "ansible.builtin.command", (0.3, 0.9), "ok"),
        ("cis : 5.2.4 SSH access is limited", "ansible.builtin.command", (0.3, 0.8), "cis_ssh"),
        ("cis : 5.4.1 Password expiry is 365 days or less", "ansible.builtin.command", (0.3, 0.8), "ok"),
        ("cis : 6.1.10 No world-writable files", "ansible.builtin.find", (3.0, 14.0), "cis_files"),
        ("cis : Write the report", "ansible.builtin.template", (0.4, 1.0), "changed"),
    ],
    "deploy.yml": [
        FACTS,
        ("shop : Download the release", "ansible.builtin.get_url", (2.0, 7.0), "changed"),
        ("shop : Unpack the release", "ansible.builtin.unarchive", (1.5, 4.0), "changed"),
        ("shop : Run the database migrations", "ansible.builtin.command", (3.0, 9.0), "migrate"),
        ("nginx : Update the site configuration", "ansible.builtin.template", (0.4, 1.0), 0.2),
        ("shop : Switch the current release", "ansible.builtin.file", (0.2, 0.5), "changed"),
        ("shop : Restart the shop", "ansible.builtin.systemd_service", (1.5, 4.0), "changed"),
        ("shop : Wait until it answers", "ansible.builtin.uri", (1.0, 6.0), "health"),
    ],
    "rollback.yml": [
        FACTS,
        ("shop : Switch to the previous release", "ansible.builtin.file", (0.2, 0.5), "changed"),
        ("shop : Restart the shop", "ansible.builtin.systemd_service", (1.5, 4.0), "changed"),
        ("shop : Wait until it answers", "ansible.builtin.uri", (1.0, 6.0), "ok"),
    ],
    "smoke-test.yml": [
        ("Shop start page answers", "ansible.builtin.uri", (0.2, 1.5), "ok"),
        ("Checkout API answers", "ansible.builtin.uri", (0.2, 2.5), "smoke"),
    ],
    "pg-backup.yml": [
        FACTS,
        ("postgresql : Find the primary", "community.postgresql.postgresql_info", (0.4, 1.0), "ok"),
        ("postgresql : Dump the databases", "ansible.builtin.command", (60.0, 420.0), "backup"),
        ("postgresql : Upload to object storage", "ansible.builtin.command", (20.0, 90.0), "changed"),
        ("postgresql : Remove dumps older than 7 days", "ansible.builtin.find", (0.5, 2.0), 0.9),
    ],
    "pg-maintenance.yml": [
        FACTS,
        ("postgresql : Vacuum and analyze", "community.postgresql.postgresql_query", (40.0, 300.0), "changed"),
        ("postgresql : Reindex bloated indexes", "community.postgresql.postgresql_query", (20.0, 120.0), 0.6),
    ],
    "pg-failover-test.yml": [
        FACTS,
        ("postgresql : Promote the replica", "ansible.builtin.command", (4.0, 12.0), "changed"),
        ("postgresql : Point the application at it", "ansible.builtin.template", (0.4, 1.0), "changed"),
        ("postgresql : Rebuild the old primary as replica", "ansible.builtin.command", (90.0, 240.0), "changed"),
    ],
}


# --- helpers ----------------------------------------------------------------------------------------


def log(msg: str) -> None:
    print(f"showcase: {msg}", flush=True)


def dev_env() -> dict[str, str]:
    path = STATE / "env"
    if not path.exists():
        sys.exit(f"showcase: {path} not found: run dev/dev.py up first")
    return dict(line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)


def sha(rng: random.Random) -> str:
    return "%040x" % rng.getrandbits(160)


def banner(kind: str, name: str) -> str:
    head = f"{kind} [{name}] " if name else f"{kind} "
    return "\r\n" + head + "*" * max(3, 79 - len(head))


def recap_line(host: str, c: dict) -> str:
    keys = ("ok", "changed", "unreachable", "failed", "skipped", "rescued", "ignored")
    return f"{host:<26} : " + " ".join(f"{k}={c.get(k, 0):<4}" for k in keys)


def ssh_key(name: str) -> str:
    with tempfile.TemporaryDirectory() as d:
        key = Path(d) / "key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)], check=True)
        return key.read_text()


def survey(*questions: dict) -> dict:
    """A one-page survey as the template form sends it: the definition and the YAML it was typed as."""

    def scalar(v) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, list):
            return "[" + ", ".join(scalar(x) for x in v) + "]"
        return json.dumps(v) if isinstance(v, str) and (v in ("yes", "no") or v[:1].isdigit()) else str(v)

    lines = ["questions:"]
    for q in questions:
        for i, (k, v) in enumerate(q.items()):
            lines.append(("  - " if i == 0 else "    ") + f"{k}: {scalar(v)}")
    return {"survey": {"questions": list(questions)}, "survey_source": "\n".join(lines) + "\n"}


# --- the API in this process ------------------------------------------------------------------------


class Client:
    """Calls the API as one signed-in user."""

    def __init__(self, http, token: str) -> None:
        self.http, self.headers = http, {"Authorization": f"Bearer {token}"}

    def call(self, method: str, path: str, body=None, expect: int | None = None):
        r = self.http.request(method, f"/api{path}", json=body, headers=self.headers)
        if r.status_code >= 400 or (expect and r.status_code != expect):
            sys.exit(f"showcase: {method} {path}: {r.status_code} {r.text}")
        return r.json() if r.content else None

    def get(self, path):
        return self.call("GET", path)

    def post(self, path, body):
        return self.call("POST", path, body)

    def patch(self, path, body):
        return self.call("PATCH", path, body)


@dataclass
class World:
    org: dict = field(default_factory=dict)
    teams: dict = field(default_factory=dict)  # name -> team
    users: dict = field(default_factory=dict)  # username -> user
    creds: dict = field(default_factory=dict)
    inventories: dict = field(default_factory=dict)
    projects: dict = field(default_factory=dict)
    templates: dict = field(default_factory=dict)  # name -> template
    schedules: dict = field(default_factory=dict)  # name -> schedule
    sources: dict = field(default_factory=dict)
    ees: dict = field(default_factory=dict)
    revisions: dict = field(default_factory=dict)  # project name -> current commit


class Showcase:
    def __init__(self, env: dict[str, str], days: int, seed: int) -> None:
        self.env, self.days, self.rng = env, days, random.Random(seed)  # noqa: S311 - made-up data, not secrets
        self.end = datetime.now(UTC).replace(microsecond=0)
        self.start = (self.end - timedelta(days=days)).replace(hour=7, minute=40, second=0)
        self.w = World()
        self.clients: dict[str, Client] = {}
        self.queue: list = []  # (time, n, action)
        self.n = 0
        self.now = self.start
        # Bookkeeping for moving the times into the past afterwards.
        self.audit_marks: list[tuple[int, datetime, str | None]] = []  # (last audit id, time, user)
        self.created: dict[tuple[str, str], datetime] = {}  # (table, id) -> time
        self.job_times: dict[str, dict] = {}  # job id -> {created_at, started_at, finished_at}
        self.sign_ins: dict[str, datetime] = {}  # username -> last sign-in

    # --- the database and the app ---

    def reset(self) -> None:
        from alembic import command
        from alembic.config import Config
        from sqlalchemy import create_engine, text
        from sqlalchemy.engine import make_url

        log("starting the dev services, stopping the dev app")
        subprocess.run([sys.executable, str(REPO / "dev" / "dev.py"), "up"], check=True)
        subprocess.run([sys.executable, str(REPO / "dev" / "dev.py"), "app", "--stop"], check=True)
        url = make_url(self.env["GLODRIK_DATABASE_URL"])
        admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            log(f"deleting the database {url.database}")
            c.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{url.database}"'))
        admin.dispose()
        cfg = Config(str(REPO / "api" / "alembic.ini"))
        cfg.attributes["url"] = url.render_as_string(hide_password=False)
        command.upgrade(cfg, "head")
        subprocess.run(
            [sys.executable, "-m", "glodrik_api", "ensure-admin", "admin"],
            cwd=REPO / "api",
            env={**os.environ, **self.env},
            check=True,
        )
        import valkey

        v = valkey.Valkey.from_url(self.env["GLODRIK_VALKEY_URL"])
        prefix = self.env.get("GLODRIK_VALKEY_PREFIX", "glodrik")
        for key in v.scan_iter(f"{prefix}:*"):
            v.delete(key)
        v.close()

    def open_app(self):
        from fastapi.testclient import TestClient

        from glodrik_api.app import create_app
        from glodrik_api.settings import Settings

        os.environ.update(self.env)
        os.environ.update(
            {
                # Its own queue, which nothing else reads; no background work but what the script does.
                "GLODRIK_VALKEY_PREFIX": f"glodrik-showcase-{uuid.uuid4().hex[:8]}",
                "GLODRIK_MAINTENANCE_INTERVAL": "0",
                "GLODRIK_SCHEDULER_INTERVAL": "0",
                "GLODRIK_NOTIFICATION_INTERVAL": "0",
                "GLODRIK_WORKER_OFFLINE_SECONDS": "86400",
            }
        )
        self.settings = Settings.from_env()
        self.http = TestClient(create_app(self.settings)).__enter__()
        self.state = self.http.app.state
        self.worker = {"Authorization": f"Bearer {self.settings.worker_token}"}

    def sign_in(self, username: str) -> Client:
        password = self.env["GLODRIK_ADMIN_PASSWORD"] if username == "admin" else self.env["GLODRIK_DEMO_PASSWORD"]
        r = self.http.post("/api/session", json={"username": username, "password": password})
        if r.status_code != 201:
            sys.exit(f"showcase: signing in as {username}: {r.status_code} {r.text}")
        self.http.cookies.clear()
        self.sign_ins[username] = self.now
        self.clients[username] = Client(self.http, r.json()["token"])
        self.mark(username)
        return self.clients[username]

    def as_(self, username: str) -> Client:
        """The user's client; a user who hasn't signed in today signs in first."""
        last = self.sign_ins.get(username)
        if username not in self.clients or last is None or last.date() != self.now.date():
            return self.sign_in(username)
        return self.clients[username]

    def mark(self, username: str | None = None) -> None:
        """The audit entries written since the last mark happened at self.now."""
        from sqlalchemy import func, select

        from glodrik_api import models as m

        with self.state.sessions() as s:
            last = s.scalar(select(func.max(m.AuditEntry.id))) or 0
        if not self.audit_marks or last > self.audit_marks[-1][0]:
            self.audit_marks.append((last, self.now, username))

    def made(self, table: str, obj: dict) -> dict:
        self.created[(table, obj["id"])] = self.now
        return obj

    def at(self, when: datetime, action: Callable[[], None]) -> None:
        self.n += 1
        heapq.heappush(self.queue, (when, self.n, action))

    def run_queue(self) -> None:
        """Runs what's planned, from the end of the setup (nothing ran before its templates existed) until now."""
        ready = self.now
        while self.queue:
            when, _, action = heapq.heappop(self.queue)
            if when < ready or when > self.end:
                continue
            self.now = when
            action()
            self.mark()

    def heartbeat(self) -> None:
        r = self.http.post(
            f"/api/internal/workers/{WORKER}/heartbeat", json={"role": "all", "version": "dev"}, headers=self.worker
        )
        if r.status_code != 200:
            sys.exit(f"showcase: heartbeat: {r.status_code} {r.text}")

    # --- the organization ---

    def build(self) -> None:
        w = self.w
        admin = self.sign_in("admin")
        self.heartbeat()
        w.org = admin.patch(
            f"/organizations/{admin.get('/organizations')[0]['id']}",
            {"name": "Acme", "description": "Acme Corporation: IT operations"},
        )
        oid = w.org["id"]
        default = admin.get(f"/teams?organization={oid}")[0]
        w.teams["Linux"] = admin.patch(f"/teams/{default['id']}", {"name": "Linux", "description": "Linux operations"})
        for name, desc in (("Web", "Web platform and the shop"), ("Database", "PostgreSQL and backups")):
            w.teams[name] = self.made(
                "teams", admin.post("/teams", {"organization_id": oid, "name": name, "description": desc})
            )
        w.ees["management"] = admin.get(f"/execution-environments?organization={oid}")[0]
        self.mark("admin")

        for username, (name, *_rest) in USERS.items():
            first = name.split()[0].lower()
            w.users[username] = self.made(
                "users",
                admin.post(
                    "/users",
                    {
                        "username": username,
                        "name": name,
                        "email": f"{first}.{name.split()[1].lower()}@{DOMAIN}",
                        "password": self.env["GLODRIK_DEMO_PASSWORD"],
                    },
                ),
            )
        for gname, (desc, members, team, role) in GROUPS.items():
            g = self.made(
                "user_groups", admin.post("/groups", {"organization_id": oid, "name": gname, "description": desc})
            )
            for u in members:
                admin.post(f"/groups/{g['id']}/members", {"username": u})
            scope = ("team", w.teams[team]["id"]) if team else ("organization", oid)
            admin.post("/grants", {"role": role, "scope_type": scope[0], "scope_id": scope[1], "group_id": g["id"]})
        self.mark("admin")

        # Shared by the organization: NetBox, GitLab, gateways, the inventories.
        self.now += timedelta(minutes=25)
        w.creds["NetBox"] = self.made(
            "credentials",
            admin.post(
                "/credentials",
                {
                    "organization_id": oid,
                    "name": "NetBox",
                    "kind": "netbox",
                    "url": f"https://netbox.{DOMAIN}",
                    "password": secrets.token_hex(20),  # made up, like the others
                },
            ),
        )
        w.creds["GitLab"] = self.made(
            "credentials",
            admin.post(
                "/credentials",
                {
                    "organization_id": oid,
                    "name": "GitLab deploy token",
                    "kind": "scm",
                    "username": "glodrik",
                    "password": "gldt-" + "x" * 20,
                },
            ),
        )
        gateways = {}
        for site, address in (("vie1", "10.20.0.5"), ("vie2", "10.20.0.6")):
            gateways[site] = self.made(
                "gateways",
                admin.post("/gateways", {"organization_id": oid, "name": f"{site}-gateway", "address": address}),
            )
        self.gateways = gateways
        self.mark("admin")

        # The Linux team: its credentials, the inventories and the NetBox source.
        self.now += timedelta(hours=1, minutes=10)
        anna = self.as_("anna.berger")
        linux = w.teams["Linux"]["id"]
        w.creds["linux"] = self.made(
            "credentials",
            anna.post(
                "/credentials",
                {
                    "team_id": linux,
                    "name": "linux-automation",
                    "username": "ansible",
                    "ssh_private_key": ssh_key("ansible@acme"),
                    "become_password": "not-a-real-one",
                },
            ),
        )
        w.creds["vault"] = self.made(
            "credentials",
            anna.post(
                "/credentials",
                {
                    "team_id": linux,
                    "name": "Vault prod",
                    "kind": "vault",
                    "username": "prod",
                    "password": "not-a-real-vault-password",
                },
            ),
        )
        anna.patch(f"/teams/{linux}", {"default_credential_id": w.creds["linux"]["id"]})
        for inv, desc in (
            ("Production", "Every production server, from NetBox"),
            ("Staging", "The shop's staging servers"),
        ):
            w.inventories[inv] = self.made(
                "inventories",
                admin.post(
                    "/inventories",
                    {
                        "organization_id": oid,
                        "name": inv,
                        "description": desc,
                    },
                ),
            )
        stg = w.inventories["Staging"]["id"]
        for name, (address, _groups) in STAGING.items():
            admin.post(f"/inventories/{stg}/hosts", {"name": name, "address": address})
        for group in ("web", "app", "db"):
            hosts = [h for h, (_a, gs) in STAGING.items() if group in gs]
            admin.post(f"/inventories/{stg}/groups", {"name": group, "hosts": hosts})
        w.sources["NetBox"] = admin.post(
            f"/inventories/{w.inventories['Production']['id']}/sources",
            {
                "name": "NetBox",
                "kind": "netbox",
                "credential_ids": [w.creds["NetBox"]["id"]],
                "options": {"group_by": ["device_roles", "sites"], "group_names_raw": True},
            },
        )
        self.mark("admin")
        self.netbox_sync(admin, first=True)
        for site, gw in gateways.items():
            g = self.group("Production", site)
            admin.patch(f"/inventories/{w.inventories['Production']['id']}/groups/{g['id']}", {"gateway_id": gw["id"]})
        self.mark("admin")

        # Projects, synced once.
        self.now += timedelta(minutes=40)
        for pname, (team, desc, *_x) in PROJECTS.items():
            owner = {"Linux": "anna.berger", "Web": "lena.fischer", "Database": "david.huber"}[team]
            c = self.as_(owner)
            p = self.made(
                "projects",
                c.post(
                    "/projects",
                    {
                        "team_id": w.teams[team]["id"],
                        "name": pname,
                        "description": desc,
                        "kind": "git",
                        "url": f"{GIT}/{pname}.git",
                        "credential_id": w.creds["GitLab"]["id"],
                        "sync_on_push": True,
                    },
                ),
            )
            w.projects[pname] = p
            secret = c.post(f"/projects/{p['id']}/webhook-secrets", {"name": "gitlab"})
            self.made("project_webhook_secrets", secret)
            self.mark(owner)
            self.project_sync(c, pname, trigger="manual")
            self.now += timedelta(minutes=3)

        # Templates, folders, surveys.
        self.now += timedelta(minutes=30)
        self.templates_linux()
        self.now = self.now.replace(hour=13, minute=5)
        self.templates_web()
        self.now += timedelta(minutes=50)
        self.templates_db()
        self.now += timedelta(minutes=35)
        self.schedules_and_notifiers()

    def group(self, inventory: str, name: str) -> dict:
        groups = self.as_("admin").get(f"/inventories/{self.w.inventories[inventory]['id']}/groups")
        return next(g for g in groups if g["name"] == name)

    def template(
        self, user: str, team: str, name: str, project: str, playbook: str, inventory: str, folder=None, **extra
    ) -> dict:
        c = self.as_(user)
        body = {
            "name": name,
            "team_id": self.w.teams[team]["id"],
            "folder_id": folder,
            "project_id": self.w.projects[project]["id"],
            "playbook": playbook,
            "limit": extra.pop("limit", "all"),
            "inventory_id": self.w.inventories[inventory]["id"],
            "execution_environment_id": extra.pop("ee", self.w.ees["management"]["id"]),
            **extra,
        }
        t = self.made("templates", c.post("/templates", body))
        self.w.templates[name] = t
        self.mark(user)
        self.now += timedelta(minutes=self.rng.randint(2, 7))
        return t

    def folder(self, user: str, team: str, name: str) -> str:
        f = self.as_(user).post("/folders", {"name": name, "team_id": self.w.teams[team]["id"]})
        self.made("folders", f)
        return f["id"]

    def templates_linux(self) -> None:
        u = "anna.berger"
        patching, compliance = self.folder(u, "Linux", "Patching"), self.folder(u, "Linux", "Compliance")
        self.template(
            u,
            "Linux",
            "Baseline configuration",
            "linux-baseline",
            "baseline.yml",
            "Production",
            description="sshd, chrony, packages and the motd on every server",
            vault_credential_ids=[self.w.creds["vault"]["id"]],
        )
        reboot_survey = survey(
            {
                "variable": "reboot",
                "label": "Reboot if needed?",
                "type": "choice",
                "choices": ["yes", "no"],
                "default": "yes",
                "required": True,
            }
        )
        self.template(
            u,
            "Linux",
            "Patch servers",
            "linux-baseline",
            "patch.yml",
            "Production",
            folder=patching,
            description="Monthly patches, one data center at a time",
            prompts=["limit"],
            **reboot_survey,
            timeout_seconds=7200,
        )
        self.template(
            u,
            "Linux",
            "Patch staging",
            "linux-baseline",
            "patch.yml",
            "Staging",
            folder=patching,
            **reboot_survey,
        )
        self.template(u, "Linux", "Rolling reboot", "linux-baseline", "reboot.yml", "Production", folder=patching)
        self.template(
            u,
            "Linux",
            "CIS benchmark audit",
            "linux-baseline",
            "cis-audit.yml",
            "Production",
            folder=compliance,
            description="CIS Level 1, report per host",
        )
        users_survey = survey(
            {"variable": "username", "label": "Username", "type": "text", "required": True},
            {
                "variable": "state",
                "label": "Present or absent?",
                "type": "choice",
                "choices": ["present", "absent"],
                "default": "present",
            },
        )
        self.template(u, "Linux", "Manage users", "linux-baseline", "users.yml", "Production", **users_survey)

    def templates_web(self) -> None:
        # The Linux team lets the Web team log in with its credential.
        self.as_("anna.berger").post(
            "/grants",
            {
                "role": "use",
                "scope_type": "credential",
                "scope_id": self.w.creds["linux"]["id"],
                "grantee_team_id": self.w.teams["Web"]["id"],
            },
        )
        self.mark("anna.berger")
        self.now += timedelta(minutes=4)
        u = "lena.fischer"
        shop = self.folder(u, "Web", "Shop")
        version = survey(
            {"variable": "shop_version", "label": "Release", "type": "text", "required": True, "default": "4.18.0"}
        )
        self.template(
            u,
            "Web",
            "Deploy shop (staging)",
            "shop-deploy",
            "deploy.yml",
            "Staging",
            folder=shop,
            **version,
            credential_id=self.w.creds["linux"]["id"],
        )
        self.template(
            u,
            "Web",
            "Deploy shop (production)",
            "shop-deploy",
            "deploy.yml",
            "Production",
            folder=shop,
            **version,
            limit="web:app",
            credential_id=self.w.creds["linux"]["id"],
        )
        self.template(
            u,
            "Web",
            "Roll back shop",
            "shop-deploy",
            "rollback.yml",
            "Production",
            folder=shop,
            limit="web:app",
            credential_id=self.w.creds["linux"]["id"],
        )
        self.template(
            u,
            "Web",
            "Smoke test",
            "shop-deploy",
            "smoke-test.yml",
            "Production",
            limit="lb",
            credential_id=self.w.creds["linux"]["id"],
        )

    def templates_db(self) -> None:
        u = "david.huber"
        c = self.as_(u)
        team = self.w.teams["Database"]["id"]
        self.w.creds["postgres"] = self.made(
            "credentials",
            c.post(
                "/credentials",
                {
                    "team_id": team,
                    "name": "postgres-ops",
                    "username": "postgres-ops",
                    "ssh_private_key": ssh_key("postgres-ops@acme"),
                },
            ),
        )
        cred = self.w.creds["postgres"]["id"]
        self.template(
            u, "Database", "PostgreSQL backup", "db-ops", "pg-backup.yml", "Production", limit="db", credential_id=cred
        )
        self.template(
            u,
            "Database",
            "PostgreSQL maintenance",
            "db-ops",
            "pg-maintenance.yml",
            "Production",
            limit="db",
            credential_id=cred,
        )
        self.template(
            u, "Database", "Failover test", "db-ops", "pg-failover-test.yml", "Staging", limit="db", credential_id=cred
        )

    def schedules_and_notifiers(self) -> None:
        w, admin = self.w, self.as_("admin")
        start = (self.start - timedelta(days=1)).strftime("%Y-%m-%dT")
        plan = [  # name, user, template, rule
            (
                "Nightly baseline",
                "anna.berger",
                "Baseline configuration",
                {"frequency": "hours", "interval": 6, "start": start + "00:15"},
            ),
            (
                "CIS audit on workdays",
                "anna.berger",
                "CIS benchmark audit",
                {"frequency": "weeks", "weekdays": ["mon", "tue", "wed", "thu", "fri"], "start": start + "06:00"},
            ),
            (
                "Patch staging on Wednesdays",
                "anna.berger",
                "Patch staging",
                {"frequency": "weeks", "weekdays": ["wed"], "start": start + "22:00"},
            ),
            (
                "Smoke test",
                "lena.fischer",
                "Smoke test",
                {"frequency": "hours", "interval": 2, "start": start + "00:30"},
            ),
            ("Nightly backup", "david.huber", "PostgreSQL backup", {"frequency": "days", "start": start + "01:30"}),
            (
                "Sunday maintenance",
                "david.huber",
                "PostgreSQL maintenance",
                {"frequency": "weeks", "weekdays": ["sun"], "start": start + "03:00"},
            ),
        ]
        for name, user, template, rule in plan:
            s = self.as_(user).post(
                "/schedules",
                {
                    "name": name,
                    "template_id": w.templates[template]["id"],
                    "timezone": TZ,
                    "rule": rule,
                    **({"survey": {"reboot": "yes"}} if "Patch" in template else {}),
                },
            )
            w.schedules[name] = self.made("schedules", s)
            self.mark(user)
            self.now += timedelta(minutes=2)
        s = admin.post(
            "/schedules",
            {
                "name": "NetBox every 6 hours",
                "inventory_source_id": w.sources["NetBox"]["id"],
                "timezone": TZ,
                "rule": {"frequency": "hours", "interval": 6, "start": start + "00:05"},
            },
        )
        w.schedules["NetBox every 6 hours"] = self.made("schedules", s)
        oid = w.org["id"]
        slack = self.made(
            "notifiers",
            admin.post(
                "/notifiers",
                {
                    "organization_id": oid,
                    "name": "#ops-alerts",
                    "kind": "slack",
                    "webhook_url": "https://hooks.slack.com/services/T0ACME/B0OPS/xxxxxxxxxxxxxxxxxxxx",
                    "timezone": TZ,
                },
            ),
        )
        admin.post(
            "/notification-subscriptions",
            {
                "notifier_id": slack["id"],
                "scope_type": "organization",
                "scope_id": oid,
                "events": ["failed", "not_started"],
            },
        )
        lena = self.as_("lena.fischer")
        teams = self.made(
            "notifiers",
            lena.post(
                "/notifiers",
                {
                    "team_id": w.teams["Web"]["id"],
                    "name": "Web team channel",
                    "kind": "teams",
                    "webhook_url": "https://prod-17.westeurope.logic.azure.com:443/workflows/0acme/triggers/manual/paths/invoke?sig=xyz",
                    "timezone": TZ,
                },
            ),
        )
        lena.post(
            "/notification-subscriptions",
            {
                "notifier_id": teams["id"],
                "scope_type": "folder",
                "scope_id": w.templates["Deploy shop (production)"]["folder_id"],
                "events": ["started", "succeeded", "failed"],
            },
        )
        self.mark("admin")

    # --- jobs ---

    def take(self, job_id: str, started: datetime) -> None:
        """The made-up worker takes a pending job."""
        from glodrik_api import dispatch

        self.heartbeat()
        dispatch.dispatch(self.state.sessions, self.state.valkey, self.state.keys, 86400)
        r = self.http.post(f"/api/internal/jobs/{job_id}/start", json={"worker": WORKER}, headers=self.worker)
        if r.status_code != 200:
            sys.exit(f"showcase: starting job {job_id}: {r.status_code} {r.text}")
        self.job_times.setdefault(job_id, {})["started_at"] = started

    def finish(self, job_id: str, events: list[dict], finished: datetime, **body) -> dict:
        from glodrik_api import events as ev

        entries = [
            (str(i).encode(), {b"job_id": job_id.encode(), b"event": json.dumps(e).encode()})
            for i, e in enumerate(events)
        ]
        ev.store(self.state.sessions, entries)
        r = self.http.post(
            f"/api/internal/jobs/{job_id}/finish", json={"event_count": len(events), **body}, headers=self.worker
        )
        if r.status_code != 200:
            sys.exit(f"showcase: finishing job {job_id}: {r.status_code} {r.text}")
        self.job_times.setdefault(job_id, {})["finished_at"] = finished
        return r.json()

    def run_job(self, job: dict, hosts: list[str], playbook: str, fate: dict) -> None:
        """Runs a launched job at self.now: started a few seconds later, finished when its tasks are done."""
        jid = job["id"]
        self.job_times.setdefault(jid, {})["created_at"] = self.now
        started = self.now + timedelta(seconds=self.rng.uniform(1.5, 6))
        events, finished, failed = Playbook(self.rng, playbook, hosts, fate, jid).run(started)
        self.take(jid, started)
        status = "failed" if failed else "successful"
        self.finish(jid, events, finished, status=status, rc=2 if failed else 0, scope=sorted(hosts))

    def launch(
        self, user: str, template: str, fate: dict | None = None, limit: str | None = None, survey: dict | None = None
    ) -> None:
        t = self.w.templates[template]
        body = {"limit": limit} if limit else {}
        if survey:
            body["survey"] = survey
        job = self.as_(user).post(f"/templates/{t['id']}/launch", body)
        self.run_job(job, self.hosts_of(t, limit), t["playbook"], fate or {})

    def scheduled(self, name: str, fate: dict | None = None) -> None:
        from sqlalchemy import select

        from glodrik_api import models as m
        from glodrik_api.routes import run_schedule

        sid = uuid.UUID(self.w.schedules[name]["id"])
        with self.state.sessions() as s:
            sch = s.scalars(select(m.Schedule).where(m.Schedule.id == sid).with_for_update()).one()
            sch.next_run_at = self.now
            job = run_schedule(s, self.state, sch, self.now)
            s.commit()
            if job is None:
                return
            jid, kind, template_id = str(job.id), job.kind, job.template_id
        if kind == "inventory_sync":
            self.netbox_sync(None, job_id=jid)
            return
        t = next(t for t in self.w.templates.values() if t["id"] == str(template_id))
        self.run_job({"id": jid}, self.hosts_of(t, None), t["playbook"], fate or {})

    def hosts_of(self, t: dict, limit: str | None) -> list[str]:
        inv = next(n for n, i in self.w.inventories.items() if i["id"] == t["inventory_id"])
        hosts = self.hosts(inv)
        pattern = limit or t["limit"]
        if pattern == "all":
            return sorted(hosts)
        wanted = set()
        for part in pattern.replace(",", ":").split(":"):
            wanted |= {h for h, groups in hosts.items() if part in groups or part == h}
        return sorted(wanted)

    def hosts(self, inventory: str) -> dict[str, set[str]]:
        """The inventory's hosts now, with their groups."""
        if inventory == "Staging":
            return {h: set(gs) for h, (_a, gs) in STAGING.items()}
        return {h: {role, site} for h, (_a, role, site) in self.production().items()}

    def production(self) -> dict:
        hosts = dict(PRODUCTION)
        day = (self.now - self.start).days
        if day >= 9:
            hosts[ADDED[0]] = ADDED[1]
        if day >= 12:
            hosts.pop(REMOVED)
        return hosts

    # --- syncs ---

    def project_sync(
        self, c: Client | None, pname: str, trigger: str = "manual", new_commit: bool = True, failed: str | None = None
    ) -> None:
        p = self.w.projects[pname]
        if trigger == "webhook":  # as the webhook route starts it: by the system, for the push
            from glodrik_api import models as m
            from glodrik_api.routes import _sync_job

            with self.state.sessions() as s:
                s.info["reason"] = "push (GitLab)"
                project = s.get(m.Project, uuid.UUID(p["id"]), with_for_update=True)
                jid = str(_sync_job(s, project, None, launched_by="push (GitLab)", trigger="webhook").id)
                for secret in project.webhook_secrets:
                    secret.last_used_at = self.now
                s.commit()
        else:
            jid = (c or self.as_("admin")).post(f"/projects/{p['id']}/sync", {})["id"]
        self.job_times[jid] = {"created_at": self.now}
        started = self.now + timedelta(seconds=self.rng.uniform(1, 4))
        self.take(jid, started)
        if new_commit or pname not in self.w.revisions:
            self.w.revisions[pname] = sha(self.rng)
        rev = self.w.revisions[pname]
        events, finished = sync_events(self.rng, jid, started, rev, failed)
        if failed:
            self.finish(jid, events, finished, status="failed", rc=2, error=failed)
            return
        _team, _desc, books, roles, collections = PROJECTS[pname]
        catalog = {
            "playbooks": [
                {
                    "path": path,
                    "name": name,
                    "plays": [{"name": name, "hosts": hosts, "become": True}],
                    "tags": [{"play": name, "tags": tags}],
                }
                for path, (name, hosts, tags) in books.items()
            ],
            "roles": [{"name": r, "path": f"roles/{r}", "source": "repository"} for r in roles],
            "collections": [
                {
                    "name": n,
                    "path": f"collections/ansible_collections/{n.replace('.', '/')}",
                    "source": "requirements",
                    "version": v,
                }
                for n, v in collections
            ],
        }
        self.finish(
            jid,
            events,
            finished,
            status="successful",
            rc=0,
            project_revision=rev,
            project_content_revision=sha(self.rng),
            playbooks=list(books),
            catalog=catalog,
        )

    def netbox_sync(self, c: Client | None, first: bool = False, job_id: str | None = None) -> None:
        src = self.w.sources["NetBox"]
        inv = self.w.inventories["Production"]["id"]
        if job_id is None:
            job_id = (c or self.as_("admin")).post(f"/inventories/{inv}/sources/{src['id']}/sync", {})["id"]
        self.job_times[job_id] = {"created_at": self.now}
        started = self.now + timedelta(seconds=self.rng.uniform(1, 4))
        self.take(job_id, started)
        hosts = self.production()
        groups: dict[str, list[str]] = {}
        for h, (_a, role, site) in hosts.items():
            groups.setdefault(role, []).append(h)
            groups.setdefault(site, []).append(h)
        inventory = {
            "_meta": {
                "hostvars": {
                    h: {
                        "ansible_host": a,
                        "device_roles": [role],
                        "sites": [site],
                        "platforms": ["rocky-linux-9"],
                        "status": {"label": "Active", "value": "active"},
                        "tags": ["managed"],
                        "custom_fields": {"backup": role == "db", "owner": "it-ops"},
                    }
                    for h, (a, role, site) in hosts.items()
                }
            },
            "all": {"children": ["ungrouped", *sorted(groups)]},
            **{g: {"hosts": sorted(hs)} for g, hs in groups.items()},
        }
        events, finished = inventory_sync_events(self.rng, job_id, started, len(hosts))
        self.finish(job_id, events, finished, status="successful", rc=0, inventory=inventory)

    # --- two weeks ---

    def plan_days(self) -> None:
        rng = self.rng
        day0 = self.start.replace(hour=0, minute=0)
        for d in range(self.days + 1):
            day = day0 + timedelta(days=d)
            weekday = day.weekday()
            # Schedules, by their rules (local time is close enough to UTC+1 here).
            for h in (0, 6, 12, 18):
                self.at(
                    day + timedelta(hours=h - 1, minutes=15),
                    lambda: self.scheduled("Nightly baseline", self.fate(0.04)),
                )
                self.at(day + timedelta(hours=h - 1, minutes=5), lambda: self.scheduled("NetBox every 6 hours"))
            for h in range(0, 24, 2):
                self.at(
                    day + timedelta(hours=h - 1, minutes=30),
                    lambda: self.scheduled("Smoke test", self.fate(0.03, smoke=0.03)),
                )
            self.at(day + timedelta(minutes=30), lambda: self.scheduled("Nightly backup", self.fate(0.0, backup=0.07)))
            if weekday < 5:
                self.at(
                    day + timedelta(hours=5), lambda: self.scheduled("CIS audit on workdays", self.fate(0.02, cis=True))
                )
            if weekday == 2:
                self.at(
                    day + timedelta(hours=21), lambda: self.scheduled("Patch staging on Wednesdays", self.fate(0.0))
                )
            if weekday == 6:
                self.at(day + timedelta(hours=2), lambda: self.scheduled("Sunday maintenance", self.fate(0.0)))
            if weekday >= 5:
                continue
            # Workdays: people at work.
            for _ in range(rng.randint(1, 3)):  # the shop on staging, then sometimes production
                t = day + timedelta(hours=rng.uniform(8.5, 15.5))
                version = f"4.{18 + d // 4}.{rng.randint(0, 3)}"
                self.at(
                    t,
                    lambda v=version: self.launch(
                        "tom.novak", "Deploy shop (staging)", self.fate(0.0, migrate=0.1), survey={"shop_version": v}
                    ),
                )
                self.at(t - timedelta(minutes=rng.randint(5, 40)), lambda: self.push("shop-deploy", "lena.fischer"))
            if d % 4 == 3:
                t = day + timedelta(hours=rng.uniform(16, 17.5))
                version = f"4.{18 + d // 4}.0"
                self.at(
                    t,
                    lambda v=version: self.launch(
                        "lena.fischer",
                        "Deploy shop (production)",
                        self.fate(0.0, health=0.25),
                        survey={"shop_version": v},
                    ),
                )
            if rng.random() < 0.5:
                self.at(day + timedelta(hours=rng.uniform(9, 16)), lambda: self.push("linux-baseline", "anna.berger"))
            if rng.random() < 0.35:
                self.at(
                    day + timedelta(hours=rng.uniform(9, 16)),
                    lambda: self.launch(
                        "jonas.wagner",
                        "Manage users",
                        self.fate(0.0),
                        survey={"username": rng.choice(["k.meier", "s.wolf", "p.lang", "r.haas"]), "state": "present"},
                    ),
                )
            if rng.random() < 0.25:
                self.at(day + timedelta(hours=rng.uniform(9, 16)), lambda: self.push("db-ops", "david.huber"))
            self.at(day + timedelta(hours=rng.uniform(8, 9.5)), lambda: self.as_("marco.rossi"))
        # One-off stories.
        self.at(day0 + timedelta(days=2, hours=10, minutes=12), self.story_rollback)
        self.at(day0 + timedelta(days=3, hours=14, minutes=40), self.story_edit_patch)
        self.at(
            day0 + timedelta(days=5, hours=11, minutes=5),
            lambda: self.launch("david.huber", "Failover test", self.fate(0.0)),
        )
        self.at(day0 + timedelta(days=6, hours=9, minutes=30), self.story_rotate)
        self.at(day0 + timedelta(days=self.days - 3, hours=19), self.story_patch_production)
        self.at(day0 + timedelta(days=self.days, hours=9, minutes=20), self.story_failed_sync)

    def fate(self, unreachable: float, **odds) -> dict:
        return {"unreachable": unreachable, **odds}

    def push(self, pname: str, user: str) -> None:
        self.as_(user)  # whoever pushed has signed in today
        self.project_sync(None, pname, trigger="webhook")

    def story_rollback(self) -> None:
        self.launch(
            "lena.fischer", "Deploy shop (production)", self.fate(0.0, health=1.0), survey={"shop_version": "4.18.2"}
        )
        self.now += timedelta(minutes=9)
        self.launch("lena.fischer", "Roll back shop", self.fate(0.0))

    def story_edit_patch(self) -> None:
        t = self.w.templates["Patch servers"]
        self.as_("anna.berger").patch(
            f"/templates/{t['id']}", {"description": "Monthly patches, vie1 first, then vie2", "timeout_seconds": 10800}
        )

    def story_rotate(self) -> None:
        c = self.w.creds["linux"]
        self.as_("anna.berger").patch(f"/credentials/{c['id']}", {"ssh_private_key": ssh_key("ansible@acme")})

    def story_patch_production(self) -> None:
        self.launch("anna.berger", "Patch servers", self.fate(0.0, reboot=0.6), limit="vie1", survey={"reboot": "yes"})
        self.now += timedelta(hours=1, minutes=10)
        self.launch("anna.berger", "Patch servers", self.fate(0.05, reboot=0.6), limit="vie2", survey={"reboot": "yes"})

    def story_failed_sync(self) -> None:
        self.as_("david.huber")
        self.project_sync(None, "db-ops", trigger="webhook", failed="git fetch: the remote end hung up unexpectedly")
        self.now += timedelta(minutes=6)
        self.project_sync(self.as_("david.huber"), "db-ops", new_commit=False)

    # --- moving everything into the past ---

    def backdate(self) -> None:
        from sqlalchemy import select, text, update

        from glodrik_api import audit, mail, recurrence
        from glodrik_api import models as m

        with self.state.sessions() as s:
            log("moving jobs, events and objects into the past")
            for jid, t in self.job_times.items():
                values = {k: v for k, v in t.items() if k in ("created_at", "started_at", "finished_at")}
                if "started_at" in values:
                    values["assigned_at"] = values["started_at"]
                s.execute(update(m.Job).where(m.Job.id == uuid.UUID(jid)).values(**values))
            s.execute(
                text("UPDATE jobs SET created_at = started_at - interval '2 seconds' WHERE created_at > started_at")
            )
            s.execute(text("UPDATE job_events SET created_at = (data->>'created')::timestamptz"))
            for (table, oid), when in self.created.items():
                q = f"UPDATE {table} SET created_at = :t WHERE id = :id"  # noqa: S608 - our own table names
                s.execute(text(q), {"t": when, "id": uuid.UUID(oid)})
            # Everything else made today is from the start (hosts, groups, grants, sources, ...).
            for table in m.Base.metadata.tables.values():
                if "created_at" in table.c and table.name not in ("jobs", "job_events", "audit_log"):
                    s.execute(
                        text(f"UPDATE {table.name} SET created_at = :t WHERE created_at > :real"),  # noqa: S608 - the models' tables
                        {"t": self.start, "real": self.end - timedelta(minutes=1)},
                    )
                if "updated_at" in table.c and "created_at" in table.c:
                    s.execute(text(f"UPDATE {table.name} SET updated_at = created_at"))  # noqa: S608 - the models' tables
            s.execute(text("UPDATE workers SET registered_at = :t, last_seen_at = now()"), {"t": self.start})
            for p in s.scalars(select(m.Project)):
                last = s.scalar(
                    select(m.Job.finished_at)
                    .where(m.Job.project_id == p.id, m.Job.kind == "project_sync", m.Job.status == "successful")
                    .order_by(m.Job.finished_at.desc())
                    .limit(1)
                )
                p.synced_at = last
            for src in s.scalars(select(m.InventorySource)):
                src.synced_at = s.scalar(select(m.Job.finished_at).where(m.Job.id == src.sync_job_id))
            for sch in s.scalars(select(m.Schedule)):
                sch.next_run_at = recurrence.next_after(sch.rule, sch.timezone, self.end)
            for username, when in self.sign_ins.items():
                s.execute(update(m.User).where(m.User.username == username).values(last_login_at=when))
            s.execute(
                text(
                    "UPDATE user_sessions SET expires_at = now() - interval '1 hour'"
                    " WHERE created_at < now() - interval '1 day'"
                )
            )
            # Notifications were sent, as they happened.
            base = self.env.get("GLODRIK_URL")
            for n in s.scalars(select(m.Notification)):
                job = s.get(m.Job, n.job_id) if n.job_id else None
                when = (
                    job.finished_at if job and n.event != "started" else job.started_at if job else None
                ) or self.start
                n.created_at = n.next_attempt_at = when
                n.subject = mail.report(s, n, s.get(m.Notifier, n.notifier_id), base).subject
                notifier = s.get(m.Notifier, n.notifier_id)
                n.recipients = [f"{notifier.kind.capitalize()} ({notifier.webhook_host})"]
                n.status, n.attempts, n.sent_at = "sent", 1, when + timedelta(seconds=2)
            s.commit()

            log("rewriting the audit log's times and its hash chain")
            ips = {u: ip for u, (_n, _t, _r, ip) in USERS.items()} | {"admin": "10.8.0.10"}
            agents = {u: AGENTS[i % len(AGENTS)] for i, u in enumerate(ips)}
            conn = s.connection()
            conn.execute(text("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_change"))
            rows = s.execute(select(m.AuditEntry).order_by(m.AuditEntry.id)).scalars().all()
            marks, i, prev = self.audit_marks, 0, audit.GENESIS
            last_time = None
            for e in rows:
                while i < len(marks) - 1 and marks[i][0] < e.id:
                    i += 1
                when = marks[i][1] if marks and marks[i][0] >= e.id else self.end
                if last_time is not None and when <= last_time:
                    when = last_time + timedelta(milliseconds=self.rng.randint(5, 400))
                e.time = last_time = when
                if e.actor_type == "user" or e.action.startswith("session."):
                    e.source, e.user_agent = ips.get(e.actor_name, "10.8.0.99"), agents.get(e.actor_name, AGENTS[0])
                else:
                    e.source, e.user_agent = None, None
                e.forwarded_for = None
                row = {c.name: getattr(e, c.name) for c in m.AuditEntry.__table__.columns}
                row["prev_hash"] = prev
                e.prev_hash, e.hash = prev, audit.entry_hash(row)
                prev = e.hash
            s.flush()
            conn.execute(text("ALTER TABLE audit_log ENABLE TRIGGER audit_log_no_change"))
            s.commit()
            bad = audit.verify(s)
            if not bad.get("ok", True):
                sys.exit(f"showcase: the audit log's chain doesn't verify: {bad}")

    def summarize(self) -> None:
        from glodrik_api import summaries

        log("summarizing the jobs")
        while summaries.summarize_pending(self.state.sessions, limit=200):
            pass


# --- made-up output -------------------------------------------------------------------------------


class Playbook:
    """The events of one run of a playbook (ansible-runner's, as the worker sends them)."""

    def __init__(self, rng: random.Random, path: str, hosts: list[str], fate: dict, job_id: str) -> None:
        self.rng, self.path, self.hosts, self.fate, self.job_id = rng, path, hosts, fate, job_id
        self.events: list[dict] = []
        self.pb_uuid = str(uuid.uuid4())

    def emit(self, event: str, t: datetime, stdout: str = "", **data) -> None:
        n = len(self.events) + 1
        self.events.append(
            {
                "uuid": str(uuid.uuid4()),
                "counter": n,
                "event": event,
                "stdout": stdout,
                "created": t.isoformat(),
                "runner_ident": self.job_id,
                "start_line": 0,
                "end_line": 0,
                "pid": 12,
                "event_data": {"playbook": self.path, "playbook_uuid": self.pb_uuid, **data},
            }
        )

    def result(self, host: str, name: str, what, run: dict) -> tuple[str, dict, str]:
        """status, res, extra text after the host."""
        rng = self.rng
        if isinstance(what, float):
            what = "changed" if rng.random() < what else "ok"
        if what in ("ok", "changed"):
            return what, {"changed": what == "changed"}, ""
        if what == "skip":
            return "skipped", {"changed": False, "skip_reason": "Conditional result was False"}, ""
        if what == "reboot":
            return (
                ("changed", {"changed": True, "rebooted": True, "elapsed": rng.randint(40, 120)}, "")
                if rng.random() < self.fate.get("reboot", 0.5)
                else ("skipped", {"changed": False, "skip_reason": "Conditional result was False"}, "")
            )
        if what == "kernel":
            msg = "Running kernel 5.14.0-611.13.1.el9_7.x86_64"
            return "ok", {"msg": msg}, ' => {\r\n    "msg": "' + msg + '"\r\n}'
        if what == "cis_ssh":
            if host in run["cis_hosts"]:
                return (
                    "ignored",
                    {
                        "changed": False,
                        "rc": 1,
                        "msg": "non-zero return code",
                        "stdout": "AllowGroups is not set in /etc/ssh/sshd_config",
                    },
                    "",
                )
            return "ok", {"changed": False}, ""
        if what == "cis_files":
            if host in run["cis_hosts"][:1]:
                return (
                    "failed",
                    {"changed": False, "msg": "2 world-writable files: /srv/shop/tmp/upload.lock, /var/tmp/report.csv"},
                    "",
                )
            return "ok", {"changed": False, "matched": 0}, ""
        if what == "migrate":
            if run.get("migrate_fail") == host:
                return (
                    "failed",
                    {
                        "changed": False,
                        "rc": 1,
                        "msg": "non-zero return code",
                        "stderr": "migration 0412_order_index: lock timeout on table orders",
                    },
                    "",
                )
            return ("changed", {"changed": True}, "") if host.startswith("app") else ("skipped", {"changed": False}, "")
        if what == "health":
            if run.get("health_fail") and host.startswith("web"):
                return (
                    "failed",
                    {
                        "changed": False,
                        "status": 502,
                        "msg": "Status code was 502 and not [200]: HTTP Error 502: Bad Gateway",
                        "url": f"http://{host}.{DOMAIN}:8080/health",
                    },
                    "",
                )
            return "ok", {"changed": False, "status": 200}, ""
        if what == "smoke":
            if run.get("smoke_fail"):
                return (
                    "failed",
                    {
                        "changed": False,
                        "status": -1,
                        "msg": "Status code was -1 and not [200]: Request failed: <urlopen error timed out>",
                        "url": f"https://shop.{DOMAIN}/api/checkout/health",
                    },
                    "",
                )
            return "ok", {"changed": False, "status": 200}, ""
        if what == "backup":
            if run.get("backup_fail") == host:
                return (
                    "failed",
                    {
                        "changed": False,
                        "rc": 1,
                        "msg": "non-zero return code",
                        "stderr": "pg_dump: error: could not write to output file: No space left on device",
                    },
                    "",
                )
            return ("changed", {"changed": True}, "") if host == run["primary"] else ("skipped", {"changed": False}, "")
        return "ok", {"changed": False}, ""

    def run(self, start: datetime) -> tuple[list[dict], datetime, bool]:
        rng, fate, hosts = self.rng, self.fate, self.hosts
        run = {
            "cis_hosts": rng.sample(hosts, k=min(len(hosts), rng.randint(0, 3))) if fate.get("cis") else [],
            "migrate_fail": rng.choice([h for h in hosts if h.startswith("app")] or [None])
            if rng.random() < fate.get("migrate", 0)
            else None,
            "health_fail": rng.random() < fate.get("health", 0),
            "smoke_fail": rng.random() < fate.get("smoke", 0),
            "backup_fail": None,
            "primary": next((h for h in hosts if h.startswith("db")), None),
        }
        if run["primary"] and rng.random() < fate.get("backup", 0):
            run["backup_fail"] = run["primary"]
        down = {h for h in hosts if rng.random() < fate.get("unreachable", 0)}
        name = PROJECT_BOOKS.get(self.path, self.path)
        t = start
        self.emit("playbook_on_start", t)
        play_uuid = str(uuid.uuid4())
        t += timedelta(milliseconds=rng.randint(200, 900))
        self.emit(
            "playbook_on_play_start",
            t,
            banner("PLAY", name),
            name=name,
            play=name,
            play_uuid=play_uuid,
            play_pattern="all",
        )
        counts = {
            h: dict.fromkeys(("ok", "changed", "unreachable", "failed", "skipped", "rescued", "ignored"), 0)
            for h in hosts
        }
        alive = list(hosts)
        line = 3
        for task_name, action, (low, high), what in PLAYBOOKS[self.path]:
            if not alive:
                break
            task_uuid = str(uuid.uuid4())
            common = {
                "play": name,
                "play_uuid": play_uuid,
                "task": task_name,
                "task_uuid": task_uuid,
                "task_action": action,
                "resolved_action": action,
                "task_path": f"/runner/project/{self.path}:{line}",
                "play_pattern": "all",
            }
            line += rng.randint(5, 12)
            self.emit("playbook_on_task_start", t, banner("TASK", task_name), name=task_name, **common)
            ends = []
            for h in list(alive):
                hs = t + timedelta(milliseconds=rng.randint(5, 60))
                self.emit("runner_on_start", hs, host=h, **common)
                dur = rng.uniform(low, high)
                he = hs + timedelta(seconds=dur)
                ends.append(he)
                timing = {
                    "host": h,
                    "remote_addr": h,
                    "start": hs.isoformat(),
                    "end": he.isoformat(),
                    "duration": round(dur, 6),
                }
                if task_name == "Gathering Facts" and h in down:
                    msg = (
                        f"Failed to connect to the host via ssh: ssh: connect to host {h} port 22: Connection timed out"
                    )
                    res = {"changed": False, "msg": msg, "unreachable": True}
                    self.emit(
                        "runner_on_unreachable",
                        he,
                        f"fatal: [{h}]: UNREACHABLE! => {json.dumps(res)}",
                        res=res,
                        **common,
                        **timing,
                    )
                    counts[h]["unreachable"] += 1
                    alive.remove(h)
                    continue
                status, res, extra = self.result(h, task_name, what, run)
                if status in ("ok", "changed"):
                    self.emit("runner_on_ok", he, f"{status}: [{h}]{extra}", res=res, **common, **timing)
                    counts[h]["ok"] += 1
                    counts[h]["changed"] += status == "changed"
                elif status == "skipped":
                    self.emit("runner_on_skipped", he, f"skipping: [{h}]", res=res, **common, **timing)
                    counts[h]["skipped"] += 1
                else:
                    shown = {k: v for k, v in res.items()}
                    text = f"fatal: [{h}]: FAILED! => {json.dumps(shown)}"
                    if status == "ignored":
                        text += "\r\n...ignoring"
                    self.emit(
                        "runner_on_failed", he, text, res=res, ignore_errors=status == "ignored", **common, **timing
                    )
                    if status == "ignored":
                        counts[h]["ignored"] += 1
                        counts[h]["ok"] += 1
                    else:
                        counts[h]["failed"] += 1
                        alive.remove(h)
            t = max(ends) + timedelta(milliseconds=rng.randint(20, 200)) if ends else t
        recap = "\r\n".join(recap_line(h, c) for h, c in counts.items())
        stats = {
            k: {h: c[k] for h, c in counts.items() if c[k]} for k in ("ok", "changed", "skipped", "ignored", "rescued")
        }
        stats |= {
            "failures": {h: c["failed"] for h, c in counts.items() if c["failed"]},
            "dark": {h: c["unreachable"] for h, c in counts.items() if c["unreachable"]},
            "processed": dict.fromkeys(counts, 1),
        }
        t += timedelta(milliseconds=rng.randint(50, 300))
        self.emit("playbook_on_stats", t, banner("PLAY RECAP", "") + "\r\n" + recap, **stats)
        failed = any(c["failed"] or c["unreachable"] for c in counts.values())
        return self.events, t + timedelta(seconds=rng.uniform(1, 3)), failed


PROJECT_BOOKS = {
    path: name for _p, (_t, _d, books, _r, _c) in PROJECTS.items() for path, (name, _h, _tags) in books.items()
}


def _local_play(rng, job_id: str, start: datetime, play: str, tasks: list[tuple[str, str]], failed: str | None = None):
    """A sync's events: one play on localhost; tasks (name, ok/skipped), the last failing if failed."""
    events: list[dict] = []
    pb_uuid, play_uuid = str(uuid.uuid4()), str(uuid.uuid4())

    def emit(event, t, stdout="", **data):
        events.append(
            {
                "uuid": str(uuid.uuid4()),
                "counter": len(events) + 1,
                "event": event,
                "stdout": stdout,
                "created": t.isoformat(),
                "runner_ident": job_id,
                "pid": 12,
                "event_data": {"playbook": "sync.yml", "playbook_uuid": pb_uuid, **data},
            }
        )

    t = start
    emit("verbose", t, "[WARNING]: No inventory was parsed, only implicit localhost is available")
    emit("playbook_on_start", t)
    emit("playbook_on_play_start", t, banner("PLAY", play), name=play, play=play, play_uuid=play_uuid)
    c = {"ok": 0, "skipped": 0, "failed": 0}
    for i, (name, status) in enumerate(tasks):
        tu = str(uuid.uuid4())
        common = {"play": play, "play_uuid": play_uuid, "task": name, "task_uuid": tu, "host": "localhost"}
        emit(
            "playbook_on_task_start",
            t,
            banner("TASK", name),
            name=name,
            **{k: v for k, v in common.items() if k != "host"},
        )
        emit("runner_on_start", t, **common)
        dur = rng.uniform(0.05, 0.4) if status != "ok" or "Fetch" not in name else rng.uniform(1.5, 6)
        e = t + timedelta(seconds=dur)
        timing = {"start": t.isoformat(), "end": e.isoformat(), "duration": round(dur, 6)}
        if failed and i == len(tasks) - 1:
            res = {"changed": False, "msg": failed, "rc": 128}
            emit(
                "runner_on_failed", e, f"fatal: [localhost]: FAILED! => {json.dumps(res)}", res=res, **common, **timing
            )
            c["failed"] += 1
        elif status == "ok":
            emit("runner_on_ok", e, "ok: [localhost]", res={"changed": False}, **common, **timing)
            c["ok"] += 1
        else:
            emit("runner_on_skipped", e, "skipping: [localhost]", res={"changed": False}, **common, **timing)
            c["skipped"] += 1
        t = e
    emit(
        "playbook_on_stats",
        t,
        banner("PLAY RECAP", "") + "\r\n" + recap_line("localhost", c),
        ok={"localhost": c["ok"]},
        skipped={"localhost": c["skipped"]} if c["skipped"] else {},
        failures={"localhost": 1} if c["failed"] else {},
        dark={},
        changed={},
        processed={"localhost": 1},
    )
    return events, t + timedelta(seconds=rng.uniform(0.5, 1.5))


def sync_events(rng, job_id: str, start: datetime, rev: str, failed: str | None):
    tasks = [
        ("Remove stale git lock files", "ok"),
        ("Find the EE's certificate authorities", "skipped"),
        ("Add the project's certificate authorities", "skipped"),
        ("Find the default branch", "ok"),
        ("Choose the branch", "ok"),
        ("Fetch the repository at main", "ok"),
    ]
    if failed:
        return _local_play(rng, job_id, start, "Sync project", tasks, failed)
    tasks += [
        (f"Keep commit {rev}", "ok"),
        ("Find requirements files", "ok"),
        ("Install collections", "ok"),
        ("Install roles", "skipped"),
        (f"Commit them on top of {rev}", "ok"),
        ("Report the commit", "ok"),
    ]
    return _local_play(rng, job_id, start, "Sync project", tasks)


def inventory_sync_events(rng, job_id: str, start: datetime, _hosts: int):
    tasks = [
        ("Find the EE's certificate authorities", "skipped"),
        ("Add the source's certificate authorities", "skipped"),
        ("Read the inventory", "ok"),
        ("Warnings", "skipped"),
    ]
    return _local_play(rng, job_id, start, "Sync inventory source", tasks)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--days", type=int, default=14, help="how many days of history (default 14)")
    p.add_argument("--seed", type=int, default=7, help="another seed tells another story")
    p.add_argument("--yes", action="store_true", help="don't ask before deleting the dev instance's data")
    args = p.parse_args()
    env = dev_env()
    if not args.yes:
        answer = input("This deletes ALL data of the dev instance. Go on? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            sys.exit("showcase: nothing changed")
    sys.path.insert(0, str(REPO / "api" / "src"))
    show = Showcase(env, args.days, args.seed)
    show.reset()
    show.open_app()
    log(f"building Acme, {show.start:%Y-%m-%d %H:%M} UTC")
    show.build()
    show.plan_days()
    log("two weeks of work")
    show.run_queue()
    show.backdate()
    show.summarize()
    show.http.__exit__(None, None, None)
    log("starting the dev app")
    subprocess.run([sys.executable, str(REPO / "dev" / "dev.py"), "app"], check=True)
    log(f"done: {env.get('GLODRIK_URL', 'http://127.0.0.1:5173')}, users {', '.join(USERS)} (GLODRIK_DEMO_PASSWORD)")


if __name__ == "__main__":
    main()
