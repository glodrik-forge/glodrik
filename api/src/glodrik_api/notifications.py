# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notifications (docs: design/notifications.md).

Collecting: when a job's status changes to running (started) or to successful, failed or error (succeeded,
failed), the session notes it (after_flush), and before the commit the notifiers subscribed to the job's
places get a row in the outbox (notifications), in the same transaction as the change. Every notifier attached
to its places, for whichever events, is recorded as the job's (job_notifiers: a notifier's Jobs tab). A scheduled run
that
didn't start is queued by the scheduler (queue_not_started).

Sending: the Sender thread in every API process takes due rows (FOR UPDATE SKIP LOCKED), renders and mails
them through the notifier's SMTP credential (mail.py renders them), and retries with a backoff before giving up.
A finished job's mail waits a little for the job's host summary, so it can name the failed hosts.
"""

from __future__ import annotations

import logging
import re
import smtplib
import ssl
import threading
import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import event, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, attributes

from . import commit_status, crypto, mail, slack, teams
from . import models as m

log = logging.getLogger(__name__)

EVENTS = ("started", "succeeded", "failed", "not_started")
STATUS_EVENTS = {"running": "started", "successful": "succeeded", "failed": "failed", "error": "failed"}
BACKOFF = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30))  # then failed
SUMMARY_WAIT = timedelta(seconds=90)  # how long a finished job's mail waits for its host summary
SMTP_TIMEOUT = 30
EMAIL_RE = re.compile(r"^[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]+$")
SMTP_URL_RE = re.compile(r"^(smtps|smtp|smtp\+insecure)://([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(:\d{1,5})?/?$")
PENDING = "glodrik_notify_jobs"


# --- Collecting ---------------------------------------------------------------------------------------


def _after_flush(session: Session, _ctx) -> None:
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, m.Job):
            added = attributes.get_history(obj, "status").added
            if added and (ev := STATUS_EVENTS.get(added[-1])):
                session.info.setdefault(PENDING, []).append((obj.id, ev))


def _before_commit(session: Session) -> None:
    session.flush()
    pending = session.info.pop(PENDING, [])
    for job_id, ev in pending:
        job = session.get(m.Job, job_id)
        if job is not None and job.trigger != "cli":  # test runs: the developer watches them in the terminal
            _queue(session, ev, job_scopes(session, job), job_id=job.id)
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


def _folder_chain(session, folder_id: uuid.UUID | None) -> list[uuid.UUID]:
    out = []
    while folder_id is not None and folder_id not in out:
        out.append(folder_id)
        f = session.get(m.Folder, folder_id)
        folder_id = f.parent_id if f else None
    return out


def _template_scopes(session, t: m.Template | None) -> dict[str, list]:
    if t is None:
        return {}
    return {"template_id": [t.id], "folder_id": _folder_chain(session, t.folder_id), "team_id": [t.team_id]}


def place_scopes(session, kind: str, obj) -> dict[str, list]:
    """A place and those above it whose subscriptions reach its jobs too, as job_scopes counts them: the
    organization, the team, a template's or folder's folders up to the top."""
    if kind == "organization":
        return {"organization_id": [obj.id]}
    if kind == "team":
        return {"organization_id": [obj.organization_id], "team_id": [obj.id]}
    if kind in ("project", "inventory", "namespace", "remote_source"):
        org = obj.organization_id
    else:  # always a team's
        org = session.get(m.Team, obj.team_id).organization_id
    scopes: dict[str, list] = {"organization_id": [org], "team_id": [obj.team_id] if obj.team_id else []}
    if kind == "folder":
        scopes["folder_id"] = _folder_chain(session, obj.id)
    elif kind == "template":
        scopes.update(_template_scopes(session, obj))
    else:
        scopes[f"{kind}_id"] = [obj.id]
    return scopes


def job_scopes(session, job: m.Job) -> dict[str, list]:
    """The places whose subscriptions a job's events go to: its organization and team, and its template
    with the template's folders now (a playbook job), its project (a project sync), inventory (an
    inventory sync), the Library's namespace (an import) or remote source (its sync)."""
    scopes: dict[str, list] = {
        "organization_id": [job.organization_id],
        "team_id": [job.team_id] if job.team_id else [],
    }
    if job.kind == "project_sync" and job.project_id:
        scopes["project_id"] = [job.project_id]
    elif job.kind == "inventory_sync" and job.inventory_id:
        scopes["inventory_id"] = [job.inventory_id]
    elif job.kind == "library_import" and job.library_namespace_id:
        scopes["namespace_id"] = [job.library_namespace_id]
    elif job.kind == "library_sync" and job.library_remote_source_id:
        scopes["remote_source_id"] = [job.library_remote_source_id]
    elif job.template_id:
        for k, v in _template_scopes(session, session.get(m.Template, job.template_id)).items():
            scopes[k] = list({*scopes.get(k, []), *v})
    return scopes


def schedule_scopes(session, sch: m.Schedule) -> dict[str, list]:
    scopes: dict[str, list] = {"organization_id": [sch.organization_id]}
    if sch.template_id:
        scopes.update(_template_scopes(session, session.get(m.Template, sch.template_id)))
    elif sch.project_id:
        p = session.get(m.Project, sch.project_id)
        scopes.update({"project_id": [sch.project_id], "team_id": [p.team_id] if p and p.team_id else []})
    elif sch.inventory_source_id and (src := session.get(m.InventorySource, sch.inventory_source_id)):
        inv = session.get(m.Inventory, src.inventory_id)
        scopes.update({"inventory_id": [src.inventory_id], "team_id": [inv.team_id] if inv and inv.team_id else []})
    elif sch.remote_source_id and (rs := session.get(m.LibraryRemoteSource, sch.remote_source_id)):
        scopes.update({"remote_source_id": [rs.id], "team_id": [rs.team_id] if rs.team_id else []})
    return scopes


def _queue(session, ev: str, scopes: dict[str, list], **ref) -> int:
    """An outbox row per notifier subscribed to one of the places for the event (once per notifier). A job's
    (job_id): every notifier attached to the places, for any event, is recorded as the job's."""
    S = m.NotificationSubscription
    conds = [getattr(S, k).in_(v) for k, v in scopes.items() if v]
    if not conds:
        return 0
    subs = session.scalars(select(S).where(or_(*conds))).all()
    if (job_id := ref.get("job_id")) is not None and subs:
        session.execute(
            pg_insert(m.job_notifiers)
            .values([{"job_id": job_id, "notifier_id": nid} for nid in {s.notifier_id for s in subs}])
            .on_conflict_do_nothing()
        )
    notifier_ids = {sub.notifier_id for sub in subs if ev in sub.events}
    for nid in sorted(notifier_ids):
        session.add(m.Notification(id=uuid.uuid4(), notifier_id=nid, event=ev, **ref))
    return len(notifier_ids)


def queue_not_started(session, sch: m.Schedule, reason: str) -> int:
    return _queue(session, "not_started", schedule_scopes(session, sch), schedule_id=sch.id, detail=reason)


# --- Sending ------------------------------------------------------------------------------------------


class SendError(Exception):
    pass


def check_smtp_url(url: str) -> bool:
    return bool(SMTP_URL_RE.match(url))


def message(mail_: mail.Mail, sender: str, to: list[str]) -> EmailMessage:
    """Plain text with an HTML alternative, the logo attached to the HTML (cid:)."""
    msg = EmailMessage()
    msg["From"] = formataddr(("Glodrik", sender))
    msg["To"] = ", ".join(to)
    msg["Subject"] = mail_.subject
    msg["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1])
    msg.set_content(mail_.text)
    msg.add_alternative(mail_.html, subtype="html")
    html: Any = list(msg.iter_parts())[1]
    html.add_related(
        mail.logo(), "image", "png", cid=f"<{mail.LOGO_CID}>", disposition="inline", filename="glodrik.png"
    )
    return msg


def send_mail(cred: m.Credential, secrets: dict, sender: str, to: list[str], mail_: mail.Mail) -> None:
    """Mails through the credential's server: smtps:// (TLS), smtp:// (STARTTLS, required) or smtp+insecure://
    (neither, for a relay next door). The server's certificate is checked against the system's CAs and the
    credential's own (certificates)."""
    u = urlparse(cred.url or "")
    host = u.hostname or ""
    ctx = ssl.create_default_context()
    if cred.certificates:
        ctx.load_verify_locations(cadata=cred.certificates)
    msg = message(mail_, sender, to)
    try:
        if u.scheme == "smtps":
            client: smtplib.SMTP = smtplib.SMTP_SSL(host, u.port or 465, timeout=SMTP_TIMEOUT, context=ctx)
        else:
            client = smtplib.SMTP(host, u.port or (587 if u.scheme == "smtp" else 25), timeout=SMTP_TIMEOUT)
        with client:
            client.ehlo()
            if u.scheme == "smtp":
                if not client.has_extn("starttls"):
                    raise SendError(
                        "the server doesn't offer STARTTLS (use smtps:// or, for a local relay, smtp+insecure://)"
                    )
                client.starttls(context=ctx)
                client.ehlo()
            if cred.username:
                client.login(cred.username, secrets.get("password", ""))
            client.send_message(msg)
    except SendError:
        raise
    except (OSError, smtplib.SMTPException, ssl.SSLError) as e:
        raise SendError(f"{type(e).__name__}: {e}") from None


def credential_secrets(key: bytes, cred: m.Credential) -> dict:
    try:
        return crypto.decrypt(key, cred.id, cred.secret)
    except crypto.DecryptError as e:
        raise SendError(f"mail server credential {cred.name}: its secrets {e}: save them again") from None


def recipients(session, notifier: m.Notifier, n: m.Notification) -> list[str]:
    out = list(notifier.recipients)
    if notifier.notify_launcher:
        user_id = None
        job = session.get(m.Job, n.job_id) if n.job_id else None
        if job is not None:
            user_id = job.launched_by_id
        schedule_id = job.schedule_id if job is not None else n.schedule_id
        if user_id is None and schedule_id and (sch := session.get(m.Schedule, schedule_id)):
            user_id = sch.changed_by_id  # a schedule's runs have no user: who set it up
        if user_id and (u := session.get(m.User, user_id)) and u.email and u.email not in out:
            out.append(u.email)
    return out


def send(
    session, notifier: m.Notifier, n: m.Notification, key: bytes, base_url: str | None, to: list[str] | None = None
) -> None:
    """Renders and sends one notification by the notifier's kind, setting its subject and recipients; raises
    SendError. to: e-mail recipients instead of the notifier's (a test)."""
    r = mail.report(session, n, notifier, base_url)
    n.subject = r.subject
    if notifier.kind in ("teams", "slack"):
        n.recipients = [f"{notifier.kind.capitalize()} ({notifier.webhook_host})"]
        try:
            url = crypto.decrypt_value(key, "notifier", notifier.id, notifier.secret or b"")
        except crypto.DecryptError as e:
            raise SendError(f"the webhook URL {e}: enter it again") from None
        if notifier.kind == "slack":
            try:
                slack.post(url, slack.message(r))
            except slack.SlackError as e:
                raise SendError(str(e)) from None
            return
        bearer = None
        if notifier.credential_id is not None:
            cred = session.get(m.Credential, notifier.credential_id)
            try:
                bearer = teams.token(cred.url, cred.username, credential_secrets(key, cred).get("password", ""))
            except teams.TeamsError as e:
                raise SendError(f"credential {cred.name}: {e}") from None
        try:
            teams.post(url, teams.message(r), bearer)
        except teams.TeamsError as e:
            raise SendError(str(e)) from None
        return
    to = recipients(session, notifier, n) if to is None else to
    n.recipients = to
    if not to:
        raise SendError("no recipients (the launcher has no e-mail address)")
    cred = session.get(m.Credential, notifier.credential_id)
    send_mail(cred, credential_secrets(key, cred), notifier.sender, to, mail.of(r))


def deliver(session, n: m.Notification, key: bytes, base_url: str | None) -> None:
    """Sends one notification, recording the result on it (the caller commits)."""
    notifier = session.get(m.Notifier, n.notifier_id)
    n.attempts += 1
    try:
        send(session, notifier, n, key, base_url)
    except SendError as e:
        if str(e).startswith("no recipients"):
            n.status, n.last_error = "failed", str(e)
            return
        n.last_error = str(e)[:2000]
        if n.attempts > len(BACKOFF):
            n.status = "failed"
        else:
            n.next_attempt_at = datetime.now(UTC) + BACKOFF[n.attempts - 1]
        return
    n.status, n.sent_at, n.last_error = "sent", datetime.now(UTC), None


def send_due(state, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    key, base = state.settings.secret_key, state.settings.public_url
    sent = 0
    with state.sessions() as session:
        ids = session.scalars(
            select(m.Notification.id)
            .where(m.Notification.status == "pending", m.Notification.next_attempt_at <= now)
            .order_by(m.Notification.next_attempt_at)
            .limit(50)
        ).all()
    for id in ids:
        with state.sessions() as session:
            n = session.scalars(
                select(m.Notification)
                .where(m.Notification.id == id, m.Notification.status == "pending")
                .with_for_update(skip_locked=True)
            ).first()
            if n is None:
                continue
            job = session.get(m.Job, n.job_id) if n.job_id else None
            if (
                job is not None
                and n.event in ("succeeded", "failed")
                and job.summarized_at is None
                and now - n.created_at < SUMMARY_WAIT
            ):
                n.next_attempt_at = now + timedelta(seconds=5)  # the host summary is on its way
            else:
                try:
                    deliver(session, n, key, base)
                    sent += n.status == "sent"
                except Exception as e:  # noqa: BLE001 - a broken notification mustn't stop the others
                    log.exception("notification %s failed", id)
                    n.status, n.last_error = "failed", f"{type(e).__name__}: {e}"[:2000]
            session.commit()
    return sent


class Sender(threading.Thread):
    """send_due() and commit_status.send_due() every interval seconds, and at once after wake()."""

    def __init__(self, state, interval: float = 5.0) -> None:
        super().__init__(name="glodrik-notifications", daemon=True)
        self.state, self.interval = state, interval
        self.stopping, self.woken = threading.Event(), threading.Event()

    def run(self) -> None:
        while not self.stopping.is_set():
            self.woken.clear()
            try:
                send_due(self.state)
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("sending notifications failed, retrying")
            try:
                commit_status.send_due(self.state)
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("reporting commit statuses failed, retrying")
            self.woken.wait(self.interval)

    def wake(self) -> None:
        self.woken.set()

    def stop(self) -> None:
        self.stopping.set()
        self.woken.set()
