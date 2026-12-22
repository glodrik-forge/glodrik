# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Commit statuses (docs: design/templates.md, "Launch by webhook").

A job a git server's webhook launched (Job.webhook with a status target) reports its state to that commit: pending
when it's launched, then success, failure, error or canceled when it ends. Collecting works like notifications.py:
the session notes the job's change (after_flush) and the outbox (commit_statuses) gets a row before the commit, in
the same transaction. A newer state replaces one not sent yet.

Sending: notifications.Sender's thread calls send_due(), which posts each due row with the credential of the webhook
secret that launched the job (kind scm: its token; for Bitbucket Data Center an HTTP access token, with the username
if set), over the project's CA certificates and TLS setting (the same git server), and retries with notifications'
backoff before giving up.
"""

from __future__ import annotations

import base64
import json
import logging
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

from sqlalchemy import event, select, update
from sqlalchemy.orm import Session, attributes

from . import crypto
from . import models as m

log = logging.getLogger(__name__)

TIMEOUT = 20
PENDING = "glodrik_commit_statuses"
STATES = {"successful": "success", "failed": "failure", "error": "error", "canceled": "canceled"}
# Each git server's words for Glodrik's states.
WORDS = {
    "github": {"pending": "pending", "success": "success", "failure": "failure", "error": "error", "canceled": "error"},
    "gitlab": {
        "pending": "pending",
        "success": "success",
        "failure": "failed",
        "error": "failed",
        "canceled": "canceled",
    },
    "gitea": {"pending": "pending", "success": "success", "failure": "failure", "error": "error", "canceled": "error"},
    "bitbucket": {
        "pending": "INPROGRESS",
        "success": "SUCCESSFUL",
        "failure": "FAILED",
        "error": "FAILED",
        "canceled": "FAILED",
    },
}
DESCRIPTIONS = {
    "pending": "Glodrik job launched",
    "success": "Glodrik job succeeded",
    "failure": "Glodrik job failed",
    "error": "Glodrik job couldn't run",
    "canceled": "Glodrik job canceled",
}


class StatusError(Exception):
    """final: trying again won't help."""

    def __init__(self, message: str, final: bool = False) -> None:
        super().__init__(message)
        self.final = final


def git_host(url: str) -> str:
    """A git URL's host: https://host/…, ssh://user@host:port/…, or scp-like user@host:path."""
    if "://" in url:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    return url.split("@", 1)[-1].split(":", 1)[0].lower()


def same_server(status_url: str, project_url: str) -> bool:
    """Whether the status URL is on the project's git server: the credential's token goes nowhere else, whatever a
    payload says."""
    host = (urllib.parse.urlsplit(status_url).hostname or "").lower()
    if not status_url.startswith("https://") and not status_url.startswith("http://"):
        return False
    git = git_host(project_url)
    return bool(git) and host == git


# --- Collecting ---------------------------------------------------------------------------------------


def _after_flush(session: Session, _ctx) -> None:
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, m.Job) and obj.trigger == "webhook" and obj.kind == "playbook":
            added = attributes.get_history(obj, "status").added
            if not added:
                continue
            state = STATES.get(added[-1]) or ("pending" if obj in session.new else None)
            if state:
                session.info.setdefault(PENDING, []).append((obj.id, state))


def _before_commit(session: Session) -> None:
    session.flush()
    pending = session.info.pop(PENDING, [])
    for job_id, state in pending:
        job = session.get(m.Job, job_id)
        if job is None or not (job.webhook or {}).get("status"):
            continue
        session.execute(
            update(m.CommitStatus)
            .where(m.CommitStatus.job_id == job_id, m.CommitStatus.status == "pending")
            .values(status="replaced")
        )
        session.add(m.CommitStatus(job_id=job_id, state=state))
    if pending:
        session.flush()


def _forget(session: Session, *_args) -> None:
    session.info.pop(PENDING, None)


def install() -> None:
    if not event.contains(Session, "after_flush", _after_flush):
        event.listen(Session, "after_flush", _after_flush)
        event.listen(Session, "before_commit", _before_commit)
        event.listen(Session, "after_rollback", _forget)
        event.listen(Session, "after_soft_rollback", _forget)


# --- Sending ------------------------------------------------------------------------------------------


def request(
    provider: str, url: str, state: str, name: str, key: str, link: str | None, token: str, username: str | None
) -> urllib.request.Request:
    """The git server's request for the commit's status. name: what it shows (the template's); key: the same for
    every job of the template, so a new run replaces the old one's status."""
    word = WORDS[provider][state]
    description = DESCRIPTIONS[state]
    headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Glodrik"}
    if provider == "github":
        body: dict = {"state": word, "context": f"glodrik/{name}", "description": description}
        headers |= {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    elif provider == "gitlab":
        body = {"state": word, "name": f"glodrik/{name}", "description": description}
        headers["PRIVATE-TOKEN"] = token
    elif provider == "gitea":
        body = {"state": word, "context": f"glodrik/{name}", "description": description}
        headers["Authorization"] = f"token {token}"
    else:
        body = {"state": word, "key": key, "name": f"Glodrik: {name}", "description": description}
        if username:
            basic = base64.b64encode(f"{username}:{token}".encode()).decode()
            headers["Authorization"] = f"Basic {basic}"
        else:
            headers["Authorization"] = f"Bearer {token}"
    if link:
        body["url" if provider == "bitbucket" else "target_url"] = link
    elif provider == "bitbucket":
        raise StatusError("Bitbucket needs a link to the job: Glodrik's public URL isn't set", final=True)
    return urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers=headers)  # noqa: S310


def _context(project: m.Project | None) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if project is not None and project.ca_credential is not None and project.ca_credential.certificates:
        ctx.load_verify_locations(cadata=project.ca_credential.certificates)
    if project is not None and project.skip_tls_verify:
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    return ctx


def post(req: urllib.request.Request, ctx: ssl.SSLContext) -> None:
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as r:  # noqa: S310
            r.read()
    except urllib.error.HTTPError as e:
        hint = {
            401: " (the credential's token isn't accepted)",
            403: " (the token may not set commit statuses)",
            404: " (no such repository or commit for this token)",
        }.get(e.code, "")
        raise StatusError(f"the git server answered {e.code} {e.reason}{hint}") from None
    except OSError as e:
        raise StatusError(f"{type(e).__name__}: {e}") from None


def deliver(session, row: m.CommitStatus, key: bytes, base_url: str | None) -> None:
    """Posts one row, recording the result on it (the caller commits)."""
    from .notifications import BACKOFF

    row.attempts += 1
    job = session.get(m.Job, row.job_id)
    target = (job.webhook or {}).get("status") if job else None
    template = session.get(m.Template, job.template_id) if job and job.template_id else None
    secret_id = (job.webhook or {}).get("secret_id") if job else None
    used = session.get(m.TemplateWebhookSecret, secret_id) if secret_id else None
    cred = used.credential if used else None
    try:
        if not target or template is None:
            raise StatusError("the template no longer exists", final=True)
        if used is None:
            raise StatusError("the webhook secret no longer exists", final=True)
        if cred is None:
            raise StatusError("the webhook secret has no status credential any more", final=True)
        try:
            secrets = crypto.decrypt(key, cred.id, cred.secret)
        except crypto.DecryptError as e:
            raise StatusError(f"credential {cred.name}: its secrets {e}: save them again") from None
        token = secrets.get("password")
        if not token:
            raise StatusError(f"credential {cred.name} has no password or token")
        link = f"{base_url.rstrip('/')}/jobs/{job.id}" if base_url else None
        req = request(
            target["provider"],
            target["url"],
            row.state,
            job.template_name or "",
            str(template.id),
            link,
            token,
            cred.username or None,
        )
        post(req, _context(session.get(m.Project, job.project_id) if job.project_id else None))
    except StatusError as e:
        row.last_error = str(e)[:2000]
        if row.attempts > len(BACKOFF) or e.final:
            row.status = "failed"
        else:
            row.next_attempt_at = datetime.now(UTC) + BACKOFF[row.attempts - 1]
        return
    row.status, row.sent_at, row.last_error = "sent", datetime.now(UTC), None


def send_due(state, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    key, base = state.settings.secret_key, state.settings.public_url
    sent = 0
    with state.sessions() as session:
        ids = session.scalars(
            select(m.CommitStatus.id)
            .where(m.CommitStatus.status == "pending", m.CommitStatus.next_attempt_at <= now)
            .order_by(m.CommitStatus.created_at)
            .limit(50)
        ).all()
    for id in ids:
        with state.sessions() as session:
            row = session.scalars(
                select(m.CommitStatus)
                .where(m.CommitStatus.id == id, m.CommitStatus.status == "pending")
                .with_for_update(skip_locked=True)
            ).first()
            if row is None:
                continue
            try:
                deliver(session, row, key, base)
                sent += row.status == "sent"
            except Exception as e:  # noqa: BLE001 - a broken status mustn't stop the others
                log.exception("commit status %s failed", id)
                row.status, row.last_error = "failed", f"{type(e).__name__}: {e}"[:2000]
            session.commit()
    return sent
