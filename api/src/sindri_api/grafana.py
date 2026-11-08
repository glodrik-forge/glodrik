"""Grafana per organization (docs: design/folders-and-permissions.md, "Statistics").

Anyone signed in to Grafana can send their own SQL to a data source, so
dashboards filtered per user would be cosmetic. Instead, each Sindri
organization gets:

- a PostgreSQL login role (grafana_orgs.role_name), member of sindri_stats
  only. The stats views return only rows of the organization mapped to the
  role that queries them (migration 0009);
- a Grafana organization with a data source "sindri" using that role, and
  copies of Sindri's dashboards, which the sindri-grafana image provisions
  into Grafana's main organization (id 1);
- its members (through groups or grants of their own) as Viewers there.

Grafana's main organization keeps the provisioned data source, whose role is
a member of sindri_stats_all and sees every organization: only system admins
are members there. Grafana doesn't sign users up by itself (the image turns
auth proxy sign-up off); the sync creates and deletes Grafana users, so a
Sindri user only ever lands in the organizations they belong to.

The sync runs in a background thread of every API instance, after changes
that matter (wake()) and every grafana_sync_interval seconds; a PostgreSQL
advisory lock keeps instances from syncing at the same time. Creating login
roles needs CREATEROLE for the API's database user.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from . import models as m
from .settings import Settings

log = logging.getLogger(__name__)

ROLE_PREFIX = "sindri_stats_o_"
MAIN_ORG = 1
MAIN_NAME = "All organizations"  # the main organization: every organization's data, for system admins
FOLDER = "sindri"
LOCK = 0x5174_6772  # pg advisory lock key: one sync at a time across instances


def role_name(org_id: uuid.UUID) -> str:
    return ROLE_PREFIX + org_id.hex[:16]


def ensure_role(db: Session, name: str, password: str) -> None:
    """A login role that may only read the stats views; sets its password."""
    if not name.startswith(ROLE_PREFIX) or not name.replace("_", "").isalnum():
        raise ValueError(name)
    db.execute(text(f"""DO $$ BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{name}') THEN
            CREATE ROLE {name} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE IN ROLE sindri_stats;
        END IF;
    END $$"""))
    statement = db.execute(text("SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', CAST(:r AS text), CAST(:p AS text))"),
                           {"r": name, "p": password}).scalar()
    db.execute(text(statement))


def drop_role(db: Session, name: str) -> None:
    if not name.startswith(ROLE_PREFIX):
        raise ValueError(name)
    db.execute(text(f"DROP ROLE IF EXISTS {name}"))


class GrafanaError(RuntimeError):
    pass


class Client:
    """Grafana's HTTP API as its admin; org: the organization to act in (X-Grafana-Org-Id)."""

    def __init__(self, url: str, user: str, password: str) -> None:
        self.url = url.rstrip("/")
        self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

    def call(self, method: str, path: str, body=None, org: int | None = None, missing_ok: bool = False):
        headers = {"Authorization": self.auth, "Content-Type": "application/json", "Accept": "application/json"}
        if org is not None:
            headers["X-Grafana-Org-Id"] = str(org)
        req = urllib.request.Request(self.url + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            if missing_ok and e.code == 404:
                return None
            raise GrafanaError(f"{method} {path}: {e.code} {e.read()[:300]!r}") from None


class Sync:
    def __init__(self, settings: Settings, sessions) -> None:
        self.settings, self.sessions = settings, sessions
        self.client = Client(settings.grafana_url, settings.grafana_admin_user, settings.grafana_admin_password)
        self.db_name = settings.grafana_db_name or make_url(settings.database_url).database

    # --- the whole sync --------------------------------------------------------------------

    def run(self, wait: bool = False) -> dict:
        """Brings Grafana and the login roles in line with Sindri's organizations and members.

        wait: if another sync is running, wait for it and sync again afterwards, instead of skipping.
        The lock is held on a connection of its own: the sync commits several times, and its
        session may get another pooled connection after each commit, where an unlock would miss.
        """
        engine = self.sessions.kw["bind"]
        with engine.connect() as lock:
            if wait:
                lock.execute(text("SELECT pg_advisory_lock(:k)"), {"k": LOCK})
            elif not lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK}).scalar():
                return {"skipped": "another instance is syncing"}
            lock.commit()
            try:
                with self.sessions() as db:
                    return self._run(db)
            finally:
                lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK})
                lock.commit()

    def _run(self, db: Session) -> dict:
        main = self.client.call("GET", f"/api/orgs/{MAIN_ORG}")
        if main["name"] != MAIN_NAME:  # Grafana calls it "Main Org."
            self.client.call("PUT", f"/api/orgs/{MAIN_ORG}", {"name": MAIN_NAME})
        dashboards, digest = self._dashboards()
        orgs = {o.id: o for o in db.scalars(select(m.Organization))}
        rows = {r.organization_id: r for r in db.scalars(select(m.GrafanaOrg))}
        summary = {"organizations": 0, "removed": 0, "dashboards": 0}
        for org in orgs.values():
            row = rows.get(org.id)
            if row is None:
                row = m.GrafanaOrg(organization_id=org.id, role_name=role_name(org.id))
                db.add(row)
                rows[org.id] = row
            self._organization(db, org, row, dashboards, digest, summary)
            summary["organizations"] += 1
        for org_id, row in list(rows.items()):
            if org_id not in orgs:
                if row.grafana_org_id is not None:
                    self.client.call("DELETE", f"/api/orgs/{row.grafana_org_id}", missing_ok=True)
                drop_role(db, row.role_name)
                db.delete(row)
                del rows[org_id]
                summary["removed"] += 1
        db.commit()
        summary["users"] = self._users(db, {o: r.grafana_org_id for o, r in rows.items()})
        return summary

    # --- organizations ---------------------------------------------------------------------

    def _organization(self, db: Session, org: m.Organization, row: m.GrafanaOrg, dashboards: list[dict],
                      digest: str, summary: dict) -> None:
        c = self.client
        current = c.call("GET", f"/api/orgs/{row.grafana_org_id}", missing_ok=True) if row.grafana_org_id else None
        if current is None:
            created = c.call("POST", "/api/orgs", {"name": self._unique_name(org)})
            row.grafana_org_id, row.dashboards_hash = created["orgId"], None
        elif current["name"] != org.name and current["name"] != self._suffixed(org):
            c.call("PUT", f"/api/orgs/{row.grafana_org_id}", {"name": self._unique_name(org)})
        gid = row.grafana_org_id
        db.commit()  # remember the Grafana organization even if the rest fails

        if c.call("GET", "/api/datasources/uid/sindri", org=gid, missing_ok=True) is None:
            password = secrets.token_urlsafe(24)
            ensure_role(db, row.role_name, password)
            db.commit()
            c.call("POST", "/api/datasources", self._datasource(row.role_name, password), org=gid)

        if row.dashboards_hash != digest:
            if c.call("GET", f"/api/folders/{FOLDER}", org=gid, missing_ok=True) is None:
                c.call("POST", "/api/folders", {"uid": FOLDER, "title": "Sindri"}, org=gid)
            for d in dashboards:
                c.call("POST", "/api/dashboards/db", {"dashboard": d, "folderUid": FOLDER, "overwrite": True,
                                                      "message": "Sindri"}, org=gid)
                summary["dashboards"] += 1
            row.dashboards_hash = digest
        row.synced_at = datetime.now(UTC)
        db.commit()

    def _suffixed(self, org: m.Organization) -> str:
        return f"{org.name} ({org.id.hex[:6]})"

    def _unique_name(self, org: m.Organization) -> str:
        """The organization's name, or with a suffix if Grafana already has an organization by that name."""
        taken = self.client.call("GET", f"/api/orgs/name/{urllib.parse.quote(org.name, safe='')}", missing_ok=True)
        return self._suffixed(org) if taken or org.name == MAIN_NAME else org.name

    def _datasource(self, user: str, password: str) -> dict:
        """Like sindri-grafana's provisioned one, with the organization's role."""
        return {
            "name": "Sindri", "uid": "sindri", "type": "grafana-postgresql-datasource", "access": "proxy",
            "url": self.settings.grafana_db_host, "user": user, "isDefault": True,
            "jsonData": {"database": self.db_name, "sslmode": self.settings.grafana_db_sslmode,
                         "postgresVersion": 1800, "timescaledb": False, "maxOpenConns": 10},
            "secureJsonData": {"password": password},
        }

    def _dashboards(self) -> tuple[list[dict], str]:
        """Sindri's dashboards as provisioned into the main organization, and a digest of them."""
        found = self.client.call("GET", f"/api/search?folderUIDs={FOLDER}&type=dash-db", org=MAIN_ORG)
        out = []
        for hit in sorted(found, key=lambda h: h["uid"]):
            d = self.client.call("GET", f"/api/dashboards/uid/{hit['uid']}", org=MAIN_ORG)["dashboard"]
            d.pop("id", None)
            d.pop("version", None)
            out.append(d)
        digest = hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()
        return out, digest

    # --- users -----------------------------------------------------------------------------

    def _desired(self, db: Session, gids: dict[uuid.UUID, int | None]) -> dict[str, tuple[m.User, set[int]]]:
        """Grafana organizations per enabled user: their Sindri organizations; system admins all of
        them and the main organization."""
        out: dict[str, tuple[m.User, set[int]]] = {}
        users = {u.id: u for u in db.scalars(select(m.User).where(m.User.disabled.is_(False)))}
        all_gids = {g for g in gids.values() if g is not None}
        for u in users.values():
            if u.is_admin:
                out[u.username] = (u, all_gids | {MAIN_ORG})
        pairs = db.execute(select(m.user_group_members.c.user_id, m.UserGroup.organization_id)
                           .join(m.UserGroup, m.UserGroup.id == m.user_group_members.c.user_group_id)).all()
        pairs += db.execute(select(m.Grant.user_id, m.Grant.organization_id).where(m.Grant.user_id.is_not(None))).all()
        for user_id, org_id in pairs:
            u, gid = users.get(user_id), gids.get(org_id)
            if u is None or gid is None:
                continue
            out.setdefault(u.username, (u, set()))[1].add(gid)
        return out

    def _users(self, db: Session, gids: dict[uuid.UUID, int | None]) -> dict:
        c, admin = self.client, self.settings.grafana_admin_user
        desired = self._desired(db, gids)
        existing = {u["login"]: u["id"] for u in c.call("GET", "/api/users/search?perpage=5000")["users"]}
        summary = {"created": 0, "deleted": 0, "added": 0, "removed": 0}
        for login, (user, orgs) in desired.items():
            if orgs and login not in existing:
                created = c.call("POST", "/api/admin/users", {
                    "login": login, "name": user.name or login, "email": user.email or "",
                    "password": secrets.token_urlsafe(32),  # never used: users come in through the auth proxy
                    "OrgId": min(orgs)})
                existing[login] = created["id"]
                summary["created"] += 1
        for gid in {g for g in gids.values() if g is not None} | {MAIN_ORG}:
            members = {u["login"]: u["userId"] for u in c.call("GET", f"/api/orgs/{gid}/users")}
            for login, (_, orgs) in desired.items():
                if gid in orgs and login not in members:
                    c.call("POST", f"/api/orgs/{gid}/users", {"loginOrEmail": login, "role": "Viewer"})
                    summary["added"] += 1
            for login, user_id in members.items():
                if login != admin and gid not in desired.get(login, (None, set()))[1]:
                    c.call("DELETE", f"/api/orgs/{gid}/users/{user_id}")
                    summary["removed"] += 1
        for login, user_id in existing.items():
            if login != admin and not desired.get(login, (None, set()))[1]:
                c.call("DELETE", f"/api/admin/users/{user_id}", missing_ok=True)
                summary["deleted"] += 1
        return summary


class SyncThread(threading.Thread):
    """Runs the sync after wake() and every interval; failures are logged and retried."""

    def __init__(self, sync: Sync, interval: float) -> None:
        super().__init__(name="sindri-grafana-sync", daemon=True)
        self.sync, self.interval = sync, interval
        self.woken, self.stopping = threading.Event(), threading.Event()
        self.last_ok_at: float | None = None  # for the topology view
        self.last_error: str | None = None

    def wake(self) -> None:
        self.woken.set()

    def run(self) -> None:
        while not self.stopping.is_set():
            self.woken.clear()
            try:
                self.sync.run()
                self.last_ok_at, self.last_error = time.time(), None
            except Exception as e:  # noqa: BLE001 - keep the thread alive, retry
                self.last_error = f"{type(e).__name__}: {e}"[:500]
                log.exception("Grafana sync failed, retrying")
            self.woken.wait(self.interval)

    def stop(self) -> None:
        self.stopping.set()
        self.woken.set()


def visible(db: Session, organization_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Grafana organization ids of synced Sindri organizations."""
    rows = db.execute(select(m.GrafanaOrg.organization_id, m.GrafanaOrg.grafana_org_id)
                      .where(m.GrafanaOrg.organization_id.in_(organization_ids),
                             m.GrafanaOrg.grafana_org_id.is_not(None))).all()
    return dict(rows)

