"""Notifications (docs: design/notifications.md).

Collecting: when a job's status changes to running (started) or to successful, failed or error (succeeded,
failed), the session notes it (after_flush), and before the commit the notifiers subscribed to the job's
places get a row in the outbox (notifications), in the same transaction as the change. A scheduled run that
didn't start is queued by the scheduler (queue_not_started).

Sending: the Sender thread in every API process takes due rows (FOR UPDATE SKIP LOCKED), renders and mails
them through the notifier's SMTP credential, and retries with a backoff before giving up. A finished job's
mail waits a little for the job's host summary, so it can name the failed hosts.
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
from urllib.parse import urlparse

from sqlalchemy import event, or_, select
from sqlalchemy.orm import Session, attributes

from . import crypto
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
        if job is not None:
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


def job_scopes(session, job: m.Job) -> dict[str, list]:
    """The places whose subscriptions a job's events go to: its organization and team, and its template
    with the template's folders now (a playbook job), its project (a project sync) or inventory (an
    inventory sync)."""
    scopes: dict[str, list] = {"organization_id": [job.organization_id],
                               "team_id": [job.team_id] if job.team_id else []}
    if job.kind == "project_sync" and job.project_id:
        scopes["project_id"] = [job.project_id]
    elif job.kind == "inventory_sync" and job.inventory_id:
        scopes["inventory_id"] = [job.inventory_id]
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
    return scopes


def _queue(session, ev: str, scopes: dict[str, list], **ref) -> int:
    """An outbox row per notifier subscribed to one of the places for the event (once per notifier)."""
    S = m.NotificationSubscription
    conds = [getattr(S, k).in_(v) for k, v in scopes.items() if v]
    if not conds:
        return 0
    notifier_ids = {sub.notifier_id for sub in session.scalars(select(S).where(or_(*conds))) if ev in sub.events}
    for nid in sorted(notifier_ids):
        session.add(m.Notification(id=uuid.uuid4(), notifier_id=nid, event=ev, **ref))
    return len(notifier_ids)


def queue_not_started(session, sch: m.Schedule, reason: str) -> int:
    return _queue(session, "not_started", schedule_scopes(session, sch), schedule_id=sch.id, detail=reason)


# --- Rendering ----------------------------------------------------------------------------------------

TITLES = {"successful": "Succeeded", "failed": "Failed", "error": "Error", "running": "Started", "canceled": "Canceled"}
KIND_WORDS = {"playbook": "Job", "project_sync": "Project sync", "inventory_sync": "Inventory sync"}


def _when(dt: datetime | None) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if dt else "–"


def _duration(a: datetime | None, b: datetime | None) -> str:
    if not a or not b:
        return "–"
    s = int((b - a).total_seconds())
    return f"{s // 3600} h {s % 3600 // 60} min" if s >= 3600 else f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def _who(job: m.Job) -> str:
    if job.trigger == "schedule":
        return f"schedule {job.schedule_name}, with {job.launched_by or 'its owner'}'s rights"
    if job.trigger == "webhook":
        return f"a push ({job.launched_by})" if job.launched_by else "a push"
    if job.trigger in ("launch", "project"):
        return f"a launch by {job.launched_by}" if job.trigger == "launch" and job.launched_by else "a project's sync"
    return job.launched_by or "–"


def _hosts(session, job: m.Job) -> list[str]:
    rows = session.scalars(select(m.JobHostSummary).where(m.JobHostSummary.job_id == job.id)).all()
    if not rows:
        return []
    failed = sorted(r.host for r in rows if r.failed and not r.unreachable)
    unreachable = sorted(r.host for r in rows if r.unreachable)
    changed = sum(1 for r in rows if not r.failed and not r.unreachable and r.changed)
    ok = len(rows) - len(failed) - len(unreachable) - changed
    lines = [f"Hosts:       {len(rows)}: {ok} ok, {changed} changed, {len(failed)} failed, {len(unreachable)} unreachable"]
    if failed:
        lines.append(f"Failed:      {', '.join(failed[:30])}{' …' if len(failed) > 30 else ''}")
    if unreachable:
        lines.append(f"Unreachable: {', '.join(unreachable[:30])}{' …' if len(unreachable) > 30 else ''}")
    return lines


def render(session, n: m.Notification, base_url: str | None) -> tuple[str, str]:
    """(subject, plain-text body)."""
    link = lambda path: f"\n{base_url.rstrip('/')}{path}\n" if base_url else ""  # noqa: E731
    if n.event == "test":
        return "[Glodrik] Test notification", f"A test from Glodrik{f' ({n.detail})' if n.detail else ''}: the notifier works.\n"
    if n.event == "not_started":
        sch = session.get(m.Schedule, n.schedule_id) if n.schedule_id else None
        name = sch.name if sch else "(deleted)"
        body = [f"The schedule {name} didn't start a run.", "", f"Why:         {n.detail}"]
        if sch:
            body += [f"Next run:    {_when(sch.next_run_at) if sch.enabled and sch.next_run_at else 'none'}"]
        return f"[Glodrik] Schedule {name} didn't start", "\n".join(body) + "\n" + (link(f"/schedules/{sch.id}/edit") if sch else "")
    job = session.get(m.Job, n.job_id) if n.job_id else None
    if job is None:
        return "[Glodrik] A job (deleted)", "The job was deleted before this notification was sent.\n"
    what = KIND_WORDS.get(job.kind, "Job")
    state = TITLES.get(job.status, job.status) if n.event != "started" else "Started"
    subject = f"[Glodrik] {state}: {job.template_name} #{job.number}"
    body = [f"{what} #{job.number} {job.template_name}: {state.lower()}.", ""]
    if job.kind == "playbook":
        body.append(f"Playbook:    {job.playbook}")
    body += [f"Started by:  {_who(job)}", f"Started:     {_when(job.started_at or job.created_at)}"]
    if n.event != "started":
        body.append(f"Duration:    {_duration(job.started_at, job.finished_at)}")
    if job.limit:
        body.append(f"Limit:       {job.limit}")
    if job.project_revision:
        body.append(f"Commit:      {job.project_revision[:12]}{f' ({job.project_branch})' if job.project_branch else ''}")
    if n.event != "started":
        body += _hosts(session, job)
    if job.error:
        body += ["", f"Error: {job.error[:2000]}"]
    return subject, "\n".join(body) + "\n" + link(f"/jobs/{job.id}")


# --- Sending ------------------------------------------------------------------------------------------

class SendError(Exception):
    pass


def check_smtp_url(url: str) -> bool:
    return bool(SMTP_URL_RE.match(url))


def send_mail(cred: m.Credential, secrets: dict, sender: str, to: list[str], subject: str, body: str) -> None:
    """Mails through the credential's server: smtps:// (TLS), smtp:// (STARTTLS, required) or smtp+insecure://
    (neither, for a relay next door). The server's certificate is checked against the system's CAs and the
    credential's own (certificates)."""
    u = urlparse(cred.url or "")
    host = u.hostname or ""
    ctx = ssl.create_default_context()
    if cred.certificates:
        ctx.load_verify_locations(cadata=cred.certificates)
    msg = EmailMessage()
    msg["From"] = formataddr(("Glodrik", sender))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1])
    msg.set_content(body)
    try:
        if u.scheme == "smtps":
            client = smtplib.SMTP_SSL(host, u.port or 465, timeout=SMTP_TIMEOUT, context=ctx)
        else:
            client = smtplib.SMTP(host, u.port or (587 if u.scheme == "smtp" else 25), timeout=SMTP_TIMEOUT)
        with client:
            client.ehlo()
            if u.scheme == "smtp":
                if not client.has_extn("starttls"):
                    raise SendError("the server doesn't offer STARTTLS (use smtps:// or, for a local relay, smtp+insecure://)")
                client.starttls(context=ctx)
                client.ehlo()
            if cred.username:
                client.login(cred.username, secrets.get("password", ""))
            client.send_message(msg)
    except SendError:
        raise
    except (OSError, smtplib.SMTPException, ssl.SSLError) as e:
        raise SendError(f"{type(e).__name__}: {e}") from None


def recipients(session, notifier: m.Notifier, n: m.Notification) -> list[str]:
    out = list(notifier.recipients)
    if notifier.notify_launcher:
        user_id = None
        if n.job_id and (job := session.get(m.Job, n.job_id)):
            user_id = job.launched_by_id
        elif n.schedule_id and (sch := session.get(m.Schedule, n.schedule_id)):
            user_id = sch.owner_id
        if user_id and (u := session.get(m.User, user_id)) and u.email and u.email not in out:
            out.append(u.email)
    return out


def deliver(session, n: m.Notification, key: bytes, base_url: str | None) -> None:
    """Renders and sends one notification, recording the result on it (the caller commits)."""
    notifier = session.get(m.Notifier, n.notifier_id)
    cred = session.get(m.Credential, notifier.credential_id)
    to = recipients(session, notifier, n)
    subject, body = render(session, n, base_url)
    n.subject, n.recipients = subject, to
    n.attempts += 1
    if not to:
        n.status, n.last_error = "failed", "no recipients (the launcher has no e-mail address)"
        return
    try:
        send_mail(cred, crypto.decrypt(key, cred.id, cred.secret), notifier.sender, to, subject, body)
    except SendError as e:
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
        ids = session.scalars(select(m.Notification.id).where(m.Notification.status == "pending",
                                                              m.Notification.next_attempt_at <= now)
                              .order_by(m.Notification.next_attempt_at).limit(50)).all()
    for id in ids:
        with state.sessions() as session:
            n = session.scalars(select(m.Notification).where(m.Notification.id == id, m.Notification.status == "pending")
                                .with_for_update(skip_locked=True)).first()
            if n is None:
                continue
            job = session.get(m.Job, n.job_id) if n.job_id else None
            if (job is not None and n.event in ("succeeded", "failed") and job.summarized_at is None
                    and now - n.created_at < SUMMARY_WAIT):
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
    """send_due() every interval seconds, and at once after wake()."""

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
            self.woken.wait(self.interval)

    def wake(self) -> None:
        self.woken.set()

    def stop(self) -> None:
        self.stopping.set()
        self.woken.set()
