# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notification mails (docs: design/notifications.md): what a notification says (report()), as plain text
and as HTML (render()).

A Report holds the facts only Glodrik knows: the job's details, its hosts by outcome, the tasks that changed
something, and the failed tasks with their hosts, file and line, module and output, grouped where hosts failed
the same way. It says nothing it can't know (what a playbook is for); sentences are made from the counts.

The HTML is written for mail clients: tables, inline styles, a light design that turns dark where the client
supports prefers-color-scheme (Apple Mail, new Outlook), and nothing that breaks without rounded corners or
<style> (Outlook desktop, Gmail). The logo is attached to the mail (cid:), since clients block remote images.
"""

from __future__ import annotations

import json
import shlex
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html import escape
from importlib import resources
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import select

from . import dates
from . import models as m
from .summaries import task_path

LOGO_CID = "logo@glodrik"
MAX_FAILURE_GROUPS = 5
MAX_HOSTS_SHOWN = 10
MAX_OUTPUT_LINES = 20
MAX_LINE = 300
MAX_CHANGES = 10
MAX_FAILED_EVENTS = 1000


def logo() -> bytes:
    return resources.files(__package__).joinpath("assets/logo.png").read_bytes()


# --- what a mail says ---------------------------------------------------------------------------------


@dataclass
class Failure:
    """One way a task failed, and the hosts it failed that way on."""

    task: str
    path: str | None
    module: str | None
    hosts: list[str]
    output: list[str]
    unreachable: bool = False


@dataclass
class Report:
    tone: str  # success, danger, warning, info
    headline: str  # "Job failed"
    title: str  # the template, project, schedule
    subtitle: str  # "Production Linux · Job #1844"
    subject: str
    banner: str | None = None  # "1 host failed · 47 ok"
    summary: str | None = None  # a sentence from the counts
    reason: str | None = None  # why it couldn't run, why a run didn't start
    tiles: list[tuple[str, str]] = field(default_factory=list)  # (value, label)
    failures: list[Failure] = field(default_factory=list)
    more_failures: int = 0  # groups left out
    output_hidden: bool = False  # the notifier leaves task output out
    hosts: dict[str, int] | None = None  # unchanged, changed, failed, unreachable (each host once)
    changes: list[tuple[str, int]] = field(default_factory=list)  # (task, hosts changed)
    more_changes: int = 0
    details: list[tuple[str, str, bool]] = field(default_factory=list)  # (label, value, monospace)
    buttons: list[tuple[str, str]] = field(default_factory=list)  # (label, url); the first is the main one
    why: str = ""  # why the recipient gets it
    settings_url: str | None = None


KIND_WORDS = {
    "playbook": "Job",
    "project_sync": "Project sync",
    "inventory_sync": "Inventory sync",
    "external": "External run",
}
OUTCOMES = {
    "successful": ("succeeded", "success"),
    "failed": ("failed", "danger"),
    "error": ("couldn't run", "danger"),
    "canceled": ("was canceled", "warning"),
}
SUBJECT_STATES = {"successful": "Succeeded", "failed": "Failed", "error": "Error", "canceled": "Canceled"}


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _when(dt: datetime | None, tz: ZoneInfo) -> str:
    return f"{dates.stamp(dt.astimezone(tz), seconds=True)} {dt.astimezone(tz):%Z}" if dt else "–"


def duration(seconds: float | None) -> str:
    if seconds is None:
        return "–"
    s = int(seconds)
    if s >= 3600:
        return f"{s // 3600} h {s % 3600 // 60} min"
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def _list(names: list[str], limit: int = MAX_HOSTS_SHOWN) -> str:
    shown = ", ".join(names[:limit])
    return f"{shown} and {len(names) - limit} more" if len(names) > limit else shown


def _who(session, job: m.Job) -> str:
    user = session.get(m.User, job.launched_by_id) if job.launched_by_id else None
    person = f"{user.name} ({user.username})" if user and user.name else job.launched_by
    if job.trigger == "schedule":
        return f"Schedule {job.schedule_name}, with {person or 'its owner'}'s rights"
    if job.trigger == "webhook":
        return f"A push ({person})" if person else "A push"
    if job.trigger == "launch":
        return f"A launch by {person}" if person else "A launch"
    if job.trigger == "relaunch":
        return f"{person}, relaunching" if person else "A relaunch"
    return person or "–"


def _short(v: object) -> str:
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= MAX_LINE else s[: MAX_LINE - 1] + "…"


def task_output(res: object) -> list[str]:
    """What a failed result says, as lines: the command, its stderr (or stdout), the message and the return
    code. Loops: the first failed item. Results of no_log tasks arrive censored."""
    if not isinstance(res, dict):
        return []
    if res.get("_ansible_no_log") or "censored" in res:
        return ["(hidden: the task has no_log)"]
    items = res.get("results")
    if isinstance(items, list):
        bad = [r for r in items if isinstance(r, dict) and (r.get("failed") or r.get("unreachable"))]
        if bad:
            label = bad[0].get("_ansible_item_label", bad[0].get("item"))
            out = ([f"item: {_short(label)}"] if label is not None else []) + task_output(bad[0])
            return out + ([f"(and {_plural(len(bad) - 1, 'more failed item')})"] if len(bad) > 1 else [])
    lines: list[str] = []
    cmd = res.get("cmd")
    if isinstance(cmd, list):
        cmd = shlex.join(str(c) for c in cmd)
    if isinstance(cmd, str) and cmd:
        lines.append(f"$ {_short(cmd)}")
    rc, msg = res.get("rc"), res.get("msg")
    text = res.get("stderr") or (res.get("stdout") if rc not in (None, 0) else "")
    if isinstance(text, str) and text.strip():
        body = [_short(x) for x in text.rstrip().splitlines()]
        keep = MAX_OUTPUT_LINES - len(lines) - 2
        if len(body) > keep:
            body = [f"… {_plural(len(body) - keep + 1, 'line')} above"] + body[-(keep - 1) :]
        lines += body
    if msg and (msg != "non-zero return code" or not lines):
        lines += [_short(x) for x in (msg if isinstance(msg, str) else json.dumps(msg, default=str)).splitlines()[:5]]
    if rc not in (None, 0):
        lines.append(f"Return code: {rc}")
    return lines


def failures(session, job: m.Job, summaries: dict[str, m.JobHostSummary]) -> list[Failure]:
    """The job's failed and unreachable results, grouped by task and output, in the order they happened.
    Results the host recovered from (rescued) are left out when the summary says the host didn't fail."""
    rows = session.execute(
        select(m.JobEvent.host, m.JobEvent.status, m.JobEvent.task_uuid, m.JobEvent.action, m.JobEvent.data)
        .where(m.JobEvent.job_id == job.id, m.JobEvent.status.in_(("failed", "unreachable")))
        .order_by(m.JobEvent.counter)
        .limit(MAX_FAILED_EVENTS)
    ).all()
    groups: dict[tuple, Failure] = {}
    for host, status, task_uuid, action, data in rows:
        h = summaries.get(host or "")
        if summaries and h is not None and not h.failed and not h.unreachable:
            continue  # rescued
        ed = (data or {}).get("event_data") or {}
        out = task_output(ed.get("res"))
        key = (task_uuid or ed.get("task"), status, tuple(out))
        g = groups.get(key)
        if g is None:
            g = groups[key] = Failure(
                task=ed.get("task") or "(no name)",
                path=task_path(ed.get("task_path")),
                module=action or ed.get("resolved_action"),
                hosts=[],
                output=out,
                unreachable=status == "unreachable",
            )
        if host and host not in g.hosts:
            g.hosts.append(host)
    return list(groups.values())


def _host_counts(summaries: dict[str, m.JobHostSummary]) -> dict[str, int]:
    c = {"unchanged": 0, "changed": 0, "failed": 0, "unreachable": 0}
    for h in summaries.values():
        c["unreachable" if h.unreachable else "failed" if h.failed else "changed" if h.changed else "unchanged"] += 1
    return c


def _place(session, kind: str, id) -> str:
    model = {
        "organization": m.Organization,
        "team": m.Team,
        "folder": m.Folder,
        "template": m.Template,
        "project": m.Project,
        "inventory": m.Inventory,
    }[kind]
    obj = session.get(model, id)
    return f"the {kind} {obj.name}" if obj else f"a {kind}"


def _why(session, notifier: m.Notifier, scopes: dict[str, list]) -> str:
    """Why the recipients get it: the most specific place the notifier is attached to that covers it."""
    S = m.NotificationSubscription
    subs = session.scalars(select(S).where(S.notifier_id == notifier.id)).all()
    for kind in ("template", "folder", "project", "inventory", "team", "organization"):
        for id in scopes.get(f"{kind}_id", []):  # a folder's chain: the nearest first
            if any(getattr(x, f"{kind}_id") == id for x in subs):
                return (
                    f"You receive this because the notifier {notifier.name} is attached to {_place(session, kind, id)}."
                )
    return f"You receive this from the notifier {notifier.name}."


def report(session, n: m.Notification, notifier: m.Notifier, base_url: str | None) -> Report:
    from .notifications import job_scopes, schedule_scopes  # noqa: PLC0415 - notifications imports this module

    tz = ZoneInfo(notifier.timezone or "UTC")
    base = base_url.rstrip("/") if base_url else None
    url = (lambda path: f"{base}{path}") if base else (lambda path: None)  # noqa: E731
    settings = url(f"/notifications?notifier={notifier.id}")

    if n.event == "test" and notifier.kind in ("teams", "slack"):
        cred = session.get(m.Credential, notifier.credential_id) if notifier.credential_id else None
        via = "the Teams workflow at" if notifier.kind == "teams" else "the Slack webhook of"
        r = Report(
            tone="info",
            headline="Test notification",
            title=notifier.name,
            subtitle="Notifier",
            subject="[Glodrik] Test notification",
            settings_url=settings,
            summary=f"The notifier works: this message went through {via} {notifier.webhook_host}.",
            why=f"You see this because of a test of the notifier {notifier.name}"
            f"{f' ({n.detail})' if n.detail else ''}.",
        )
        r.details = [
            ("Notifier", notifier.name, False),
            ("Workflow" if notifier.kind == "teams" else "Webhook", notifier.webhook_host or "–", False),
            *(
                [("Entra app", cred.name if cred else "none (the trigger accepts anyone)", False)]
                if notifier.kind == "teams"
                else []
            ),
            ("Sent", _when(n.created_at or datetime.now(UTC), tz), False),
        ]
        if settings:
            r.buttons = [("View notifier", settings)]
        return r
    if n.event == "test":
        cred = session.get(m.Credential, notifier.credential_id)
        server = urlparse(cred.url or "").hostname if cred else None
        r = Report(
            tone="info",
            headline="Test notification",
            title=notifier.name,
            subtitle="Notifier",
            subject="[Glodrik] Test notification",
            settings_url=settings,
            summary=f"The notifier works: this mail went through {server or 'its mail server'}.",
            why=f"You receive this because of a test of the notifier {notifier.name}"
            f"{f' ({n.detail})' if n.detail else ''}.",
        )
        r.details = [
            ("Notifier", notifier.name, False),
            ("Sender", notifier.sender, False),
            ("Mail server", f"{cred.name} ({server})" if cred else "–", False),
            ("Sent", _when(n.created_at or datetime.now(UTC), tz), False),
        ]
        if settings:
            r.buttons = [("View notifier", settings)]
        return r

    if n.event == "not_started":
        sch = session.get(m.Schedule, n.schedule_id) if n.schedule_id else None
        name = sch.name if sch else "(deleted)"
        r = Report(
            tone="warning",
            headline="Scheduled run didn't start",
            title=name,
            subtitle="Schedule",
            subject=f"[Glodrik] Schedule {name} didn't start",
            reason=n.detail,
            settings_url=settings,
            why=_why(session, notifier, schedule_scopes(session, sch)) if sch else "",
        )
        if sch:
            target = (
                session.get(m.Template, sch.template_id)
                if sch.template_id
                else session.get(m.Project, sch.project_id)
                if sch.project_id
                else session.get(m.InventorySource, sch.inventory_source_id)
            )
            what = "Template" if sch.template_id else "Project" if sch.project_id else "Inventory source"
            owner = session.get(m.User, sch.owner_id) if sch.owner_id else None
            r.details = [
                (what, target.name if target else "–", False),
                ("Owner", owner.username if owner else "–", False),
                ("Due", _when(n.created_at, tz), False),
                ("Next run", _when(sch.next_run_at, tz) if sch.enabled and sch.next_run_at else "none", False),
            ]
            if link := url(f"/schedules/{sch.id}/edit"):
                r.buttons = [("View schedule", link)]
        return r

    job = session.get(m.Job, n.job_id) if n.job_id else None
    if job is None:
        return Report(
            tone="info",
            headline="Job deleted",
            title="(deleted)",
            subtitle="",
            subject="[Glodrik] A job (deleted)",
            settings_url=settings,
            summary="The job was deleted before this notification was sent.",
        )
    return _job_report(session, n, notifier, job, tz, url, settings, _why(session, notifier, job_scopes(session, job)))


def _job_report(session, n, notifier, job: m.Job, tz, url, settings, why) -> Report:
    what = KIND_WORDS.get(job.kind, "Job")
    inventory = session.get(m.Inventory, job.inventory_id) if job.inventory_id else None
    project = session.get(m.Project, job.project_id) if job.project_id else None
    started = n.event == "started" or job.status in ("pending", "waiting", "running")
    word, tone = ("started", "info") if started else OUTCOMES.get(job.status, (job.status, "info"))
    subtitle = " · ".join(
        x for x in (inventory.name if inventory and job.kind != "project_sync" else None, f"{what} #{job.number}") if x
    )
    r = Report(
        tone=tone,
        headline=f"{what} {word}",
        title=job.template_name,
        subtitle=subtitle,
        subject=f"[Glodrik] {'Started' if started else SUBJECT_STATES.get(job.status, job.status)}: "
        f"{job.template_name} #{job.number}",
        why=why,
        settings_url=settings,
    )
    job_url = url(f"/jobs/{job.id}")

    summaries = {h.host: h for h in session.scalars(select(m.JobHostSummary).where(m.JobHostSummary.job_id == job.id))}
    playbook = job.kind in ("playbook", "external")  # an external run's output is a playbook's too
    if not started:
        fails = failures(session, job, summaries) if job.status in ("failed", "error") else []
        r.failures, r.more_failures = fails[:MAX_FAILURE_GROUPS], max(0, len(fails) - MAX_FAILURE_GROUPS)
        r.output_hidden = not notifier.include_output
        if r.output_hidden:
            for f in r.failures:
                f.output = []
        if job.error:
            r.reason = job.error[:2000]
        if playbook and summaries:
            c = r.hosts = _host_counts(summaries)
            total, bad = len(summaries), c["failed"] + c["unreachable"]
            ok = c["unchanged"] + c["changed"]
            if bad:
                states = [
                    _plural(c["failed"], "host") + " failed" if c["failed"] else None,
                    f"{c['unreachable']} unreachable" if c["unreachable"] else None,
                    f"{ok} ok",
                ]
                r.banner = " · ".join(p for p in states if p)
                if c["changed"]:
                    r.summary = (
                        f"{_plural(c['changed'], 'other host')} reported changes, so changes may already"
                        " have been applied. Check the output before relaunching."
                    )
            else:
                r.banner = f"{_plural(total, 'host')} completed · no failures"
            r.tiles = [
                (str(total), "Hosts"),
                (str(bad), "Failed hosts") if bad else (str(c["changed"]), "Changed hosts"),
                (duration(_seconds(job)), "Duration"),
            ]
            stats = session.scalars(
                select(m.JobTaskStat)
                .where(m.JobTaskStat.job_id == job.id, m.JobTaskStat.changed > 0)
                .order_by(m.JobTaskStat.started_at, m.JobTaskStat.id)
            ).all()
            r.changes = [(t.task or t.action or "(no name)", t.changed) for t in stats[:MAX_CHANGES]]
            r.more_changes = max(0, len(stats) - MAX_CHANGES)
        elif playbook and job.status == "failed" and not r.failures and not r.reason:
            r.summary = "The playbook failed before any host ran a task; the job's output says why."
        elif not playbook:
            r.tiles = [(duration(_seconds(job)), "Duration")]
            if job.kind == "inventory_sync" and job.inventory_changes and job.status == "successful":
                ch = job.inventory_changes
                parts = [
                    f"{ch.get(f'{k}_{v}', 0)} {k} {v}"
                    for k in ("hosts", "groups")
                    for v in ("added", "changed", "removed")
                    if ch.get(f"{k}_{v}")
                ]
                r.banner = " · ".join(parts) if parts else "No changes"
            elif job.kind == "project_sync" and job.status == "successful" and job.project_revision:
                r.banner = f"Synced {job.project_branch or 'the default branch'} at {job.project_revision[:7]}"

    # details
    d: list[tuple[str, str, bool]] = []
    if job.kind == "playbook":
        d.append(("Template", job.template_name, False))
    if job.kind == "inventory_sync" and job.inventory_source_id:
        src = session.get(m.InventorySource, job.inventory_source_id)
        d.append(("Source", src.name if src else "–", False))
    if project:
        d.append(("Project", project.name, False))
    if job.playbook and playbook:
        d.append(("Playbook", job.playbook, True))
    if inventory and job.kind != "project_sync":
        d.append(("Inventory", inventory.name, False))
    if job.project_revision:
        d.append(("Revision", " · ".join(x for x in (job.project_branch, job.project_revision[:7]) if x), True))
    git = (job.external or {}).get("git") or {}
    if git.get("commit"):
        d.append(
            (
                "Revision",
                " · ".join(x for x in (git.get("branch"), git["commit"][:7]) if x)
                + (" (uncommitted changes)" if git.get("dirty") else ""),
                True,
            )
        )
    if job.limit:
        d.append(("Limit", job.limit, True))
    d.append(("Triggered by", _who(session, job), False))
    d.append(("Started", _when(job.started_at or job.created_at, tz), False))
    if not started and job.finished_at:
        d.append(("Finished", _when(job.finished_at, tz), False))
    if job.ee_image and playbook:
        d.append(("Environment", job.ee_image, True))
    r.details = d

    if job_url:
        failed = r.failures and not started
        main = (
            (
                ("View failed task" if len(r.failures) == 1 and not r.more_failures else "View failed tasks"),
                f"{job_url}?{urlencode([('status', 'failed'), ('status', 'unreachable')])}",
            )
            if failed
            else ("View job run", job_url)
        )
        r.buttons = [main]
        if failed:
            r.buttons.append(("View full job output", job_url))
        if playbook and summaries and not started:
            r.buttons.append(("View host results", f"{job_url}?tab=hosts"))
    return r


def _seconds(job: m.Job) -> float | None:
    if job.started_at and job.finished_at:
        return (job.finished_at - job.started_at).total_seconds()
    return None


# --- plain text ---------------------------------------------------------------------------------------


def text(r: Report) -> str:
    out = [f"{r.headline}: {r.title}", r.subtitle, ""] if r.subtitle else [f"{r.headline}: {r.title}", ""]
    if r.banner:
        out += [r.banner, ""]
    if r.reason:
        out += [r.reason, ""]
    if r.summary:
        out += [r.summary, ""]
    for f in r.failures:
        out.append(f"{'Unreachable' if f.unreachable else 'Failed task'}: {f.task}")
        out.append(f"  Hosts:    {_list(f.hosts)}")
        if f.path:
            out.append(f"  Location: {f.path}")
        if f.module and not f.unreachable:
            out.append(f"  Module:   {f.module}")
        out += [f"  | {x}" for x in f.output]
        out.append("")
    if r.more_failures:
        out += [f"… and {_plural(r.more_failures, 'more failure')} (see the job).", ""]
    if r.output_hidden and r.failures:
        out += ["(Task output is left out of this notifier's mails.)", ""]
    if r.hosts:
        c = r.hosts
        out += [
            f"Hosts: {c['unchanged']} unchanged, {c['changed']} changed, {c['failed']} failed, "
            f"{c['unreachable']} unreachable",
            "",
        ]
    if r.changes:
        out.append("Changes:")
        out += [f"  {task}: changed on {_plural(k, 'host')}" for task, k in r.changes]
        if r.more_changes:
            out.append(f"  … and {_plural(r.more_changes, 'more task')}")
        out.append("")
    width = max((len(label) for label, _, _ in r.details), default=0) + 2
    out += [f"{label + ':':<{width}}{value}" for label, value, _ in r.details]
    if r.tiles and any(label == "Duration" for _, label in r.tiles):
        out.append(f"{'Duration:':<{width}}{next(v for v, label in r.tiles if label == 'Duration')}")
    if r.buttons:
        out += [""] + [f"{label}: {link}" for label, link in r.buttons]
    if r.why:
        out += ["", "-- ", r.why]
        if r.settings_url:
            out.append(f"Notification settings: {r.settings_url}")
    return "\n".join(out).rstrip() + "\n"


# --- HTML ---------------------------------------------------------------------------------------------

# (light, dark) per role; no purple anywhere.
C = {
    "page": ("#eef1f3", "#0e1113"),
    "card": ("#ffffff", "#171b1f"),
    "box": ("#f7f9fa", "#1d2227"),
    "line": ("#d8dee3", "#2d343a"),
    "text": ("#1d2227", "#e7eaed"),
    "muted": ("#5a6670", "#9aa5ae"),
    "success": ("#1d7a3a", "#71d68a"),
    "success-bg": ("#e9f6ed", "#132c1b"),
    "success-line": ("#9fd3ad", "#2e6a40"),
    "danger": ("#b3261e", "#ff8f86"),
    "danger-bg": ("#fdeceb", "#361613"),
    "danger-line": ("#efaaa4", "#7a2e28"),
    "warning": ("#8a5800", "#ffc766"),
    "warning-bg": ("#fff4df", "#332912"),
    "warning-line": ("#efc777", "#7a5c1f"),
    "info": ("#0d6b67", "#62d0c7"),
    "info-bg": ("#e5f4f2", "#0f2d2b"),
    "info-line": ("#98ccc7", "#2a6b66"),
    "button": ("#0d6b67", "#2aa198"),
    "button-text": ("#ffffff", "#0e1113"),
    "code": ("#1d2227", "#f1d4d1"),
    "code-bg": ("#fbf3f2", "#2a1513"),
    "code-line": ("#ecc9c5", "#5e2a25"),
    "bar-unchanged": ("#aab4bc", "#56616a"),
    "bar-changed": ("#2aa198", "#3fbfb4"),
    "bar-failed": ("#c9190b", "#ff6b5e"),
    "bar-unreachable": ("#e09b00", "#f0b43c"),
}
ICONS = {"success": "✓", "danger": "✕", "warning": "!", "info": "i"}
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
ROW_LABELS = {"unchanged": "Unchanged", "changed": "Changed", "failed": "Failed", "unreachable": "Unreachable"}


def _c(role: str) -> str:
    return C[role][0]


def _style_block() -> str:
    """Dark colours for the classes below, where the client honours prefers-color-scheme."""
    rules = [
        f".g-{role}{{color:{dark}!important}}" for role, (_, dark) in C.items() if not role.endswith(("-bg", "-line"))
    ]
    rules += [f".g-bg-{role}{{background-color:{dark}!important}}" for role, (_, dark) in C.items()]
    rules += [f".g-line-{role}{{border-color:{dark}!important}}" for role, (_, dark) in C.items()]
    return (
        "<style>:root{color-scheme:light dark;supported-color-schemes:light dark}"
        "@media (prefers-color-scheme:dark){" + "".join(rules) + "}"
        "@media (max-width:620px){.g-tile{display:block!important;width:auto!important;padding:0 0 8px!important}"
        ".g-pad{padding-left:16px!important;padding-right:16px!important}}</style>"
    )


def _section(title: str, body: str) -> str:
    return (
        f'<tr><td class="g-pad" style="padding:0 28px 18px">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="g-bg-box g-line-line" '
        f'style="background:{_c("box")};border:1px solid {_c("line")};border-radius:8px">'
        f'<tr><td style="padding:16px 18px">'
        f'<div class="g-text" style="font-size:17px;font-weight:700;color:{_c("text")};margin:0 0 10px">{escape(title)}</div>'
        f"{body}</td></tr></table></td></tr>"
    )


def _rows(details: list[tuple[str, str, bool]]) -> str:
    out = []
    for i, (label, value, mono) in enumerate(details):
        border = f"border-top:1px solid {_c('line')};" if i else ""
        font = f"font-family:{MONO};font-size:13px;" if mono else ""
        out.append(
            f'<tr><td class="g-muted g-line-line" valign="top" style="{border}padding:6px 12px 6px 0;'
            f'font-weight:600;color:{_c("muted")};white-space:nowrap;width:120px">{escape(label)}</td>'
            f'<td class="g-text g-line-line" style="{border}padding:6px 0;color:{_c("text")};{font}'
            f'word-break:break-word">{escape(value)}</td></tr>'
        )
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:14px">{"".join(out)}</table>'


def _pill(text_: str, tone: str, size: int = 16) -> str:
    return (
        f'<tr><td class="g-pad" style="padding:0 28px 18px"><table role="presentation" width="100%" cellpadding="0" '
        f'cellspacing="0"><tr><td align="center" class="g-bg-{tone}-bg g-line-{tone}-line g-{tone}" '
        f'style="background:{_c(tone + "-bg")};border:1px solid {_c(tone + "-line")};border-radius:8px;'
        f'padding:11px 14px;font-size:{size}px;font-weight:700;color:{_c(tone)}">{escape(text_)}</td></tr>'
        f"</table></td></tr>"
    )


def _tiles(tiles: list[tuple[str, str]]) -> str:
    cells = []
    for i, (value, label) in enumerate(tiles):
        gap = "padding-left:10px;" if i else ""
        cells.append(
            f'<td class="g-tile" width="{100 // len(tiles)}%" style="{gap}" valign="top">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="g-bg-box g-line-line" '
            f'style="background:{_c("box")};border:1px solid {_c("line")};border-radius:8px">'
            f'<tr><td align="center" style="padding:12px 6px">'
            f'<div class="g-text" style="font-size:26px;font-weight:700;color:{_c("text")};line-height:1.2">{escape(value)}</div>'
            f'<div class="g-muted" style="font-size:13px;color:{_c("muted")}">{escape(label)}</div>'
            f"</td></tr></table></td>"
        )
    return (
        f'<tr><td class="g-pad" style="padding:0 28px 18px"><table role="presentation" width="100%" cellpadding="0" '
        f'cellspacing="0"><tr>{"".join(cells)}</tr></table></td></tr>'
    )


def _code(lines: list[str], top: int = 10) -> str:
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:{top}px">'
        f'<tr><td class="g-bg-code-bg g-line-code-line g-code" style="background:{_c("code-bg")};'
        f"border:1px solid {_c('code-line')};border-radius:6px;padding:10px 12px;font-family:{MONO};font-size:12px;"
        f'line-height:1.5;color:{_c("code")};white-space:pre-wrap;word-break:break-all">'
        f"{'<br>'.join(escape(x).replace('  ', ' &nbsp;') for x in lines)}</td></tr></table>"
    )


def _failure(f: Failure) -> str:
    rows = [("Hosts" if len(f.hosts) != 1 else "Host", _list(f.hosts) or "–", True)]
    if f.path:
        rows.append(("Location", f.path, True))
    if f.module and not f.unreachable:
        rows.append(("Module", f.module, True))
    body = _rows([("Task", f.task, False), *rows])
    if f.output:
        body += _code(f.output)
    return _section("Unreachable" if f.unreachable else "Failed task", body)


def _hosts_section(c: dict[str, int]) -> str:
    total = sum(c.values()) or 1
    rows = []
    for i, (key, label) in enumerate(ROW_LABELS.items()):
        border = f"border-top:1px solid {_c('line')};" if i else ""
        rows.append(
            f'<tr><td class="g-text g-line-line" style="{border}padding:6px 0;color:{_c("text")}">'
            f'<span class="g-bar-{key}" style="color:{_c("bar-" + key)};font-size:14px">&#9679;</span>&nbsp; {label}</td>'
            f'<td align="right" class="g-text g-line-line" style="{border}padding:6px 0;color:{_c("text")};'
            f'font-weight:600">{c[key]}</td></tr>'
        )
    bar = "".join(
        f'<td class="g-bg-bar-{k}" width="{max(1, round(100 * v / total))}%" '
        f'style="background:{_c("bar-" + k)};height:10px;font-size:0;line-height:0">&nbsp;</td>'
        for k, v in c.items()
        if v
    )
    return _section(
        "Host results",
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:12px;'
        f'border-radius:5px;overflow:hidden"><tr>{bar}</tr></table>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:14px">'
        f"{''.join(rows)}</table>",
    )


def _changes(r: Report) -> str:
    rows = []
    for i, (task, k) in enumerate(r.changes):
        border = f"border-top:1px solid {_c('line')};" if i else ""
        rows.append(
            f'<tr><td class="g-text g-line-line" style="{border}padding:6px 12px 6px 0;color:{_c("text")}">'
            f'{escape(task)}</td><td align="right" class="g-muted g-line-line" style="{border}padding:6px 0;'
            f'color:{_c("muted")};white-space:nowrap">{_plural(k, "host")}</td></tr>'
        )
    if r.more_changes:
        rows.append(
            f'<tr><td colspan="2" class="g-muted g-line-line" style="border-top:1px solid {_c("line")};'
            f'padding:6px 0;color:{_c("muted")}">and {_plural(r.more_changes, "more task")}</td></tr>'
        )
    return _section(
        "Changes",
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="font-size:14px">{"".join(rows)}</table>',
    )


def _note(text_: str) -> str:
    return (
        f'<tr><td class="g-pad g-muted" style="padding:0 28px 18px;font-size:13px;font-style:italic;'
        f'color:{_c("muted")}">{escape(text_)}</td></tr>'
    )


def _buttons(buttons: list[tuple[str, str]]) -> str:
    if not buttons:
        return ""
    (label, href), rest = buttons[0], buttons[1:]
    links = " &nbsp;·&nbsp; ".join(
        f'<a href="{escape(h)}" class="g-info" style="color:{_c("info")};text-decoration:underline">{escape(lb)}</a>'
        for lb, h in rest
    )
    return (
        f'<tr><td align="center" style="padding:4px 28px 22px">'
        f'<table role="presentation" cellpadding="0" cellspacing="0"><tr><td class="g-bg-button" align="center" '
        f'style="background:{_c("button")};border-radius:6px"><a href="{escape(href)}" class="g-button-text" '
        f'style="display:inline-block;padding:12px 28px;font-size:16px;font-weight:700;color:{_c("button-text")};'
        f'text-decoration:none">{escape(label)} &rarr;</a></td></tr></table>'
        + (f'<div style="padding-top:12px;font-size:14px">{links}</div>' if links else "")
        + "</td></tr>"
    )


def html(r: Report, logo_src: str = f"cid:{LOGO_CID}") -> str:
    tone = r.tone
    parts = [
        # header
        f'<tr><td align="center" style="padding:26px 28px 6px"><table role="presentation" cellpadding="0" '
        f'cellspacing="0"><tr><td valign="middle"><img src="{escape(logo_src)}" width="44" height="44" alt="" '
        f'style="display:block;border:0"></td><td valign="middle" class="g-text" style="padding-left:12px;font-size:26px;'
        f'font-weight:800;letter-spacing:3px;color:{_c("text")}">GLODRIK</td></tr></table></td></tr>',
        f'<tr><td class="g-pad" style="padding:6px 28px 18px"><table role="presentation" width="100%" cellpadding="0" '
        f'cellspacing="0"><tr><td class="g-line-line" width="50%" style="border-bottom:1px solid {_c("line")};font-size:0">&nbsp;</td>'
        f'<td class="g-muted" nowrap style="padding:0 12px;font-size:11px;letter-spacing:4px;color:{_c("muted")}">'
        f'AUTOMATION REPORT</td><td class="g-line-line" width="50%" style="border-bottom:1px solid {_c("line")};font-size:0">&nbsp;</td>'
        f"</tr></table></td></tr>",
        # headline
        f'<tr><td class="g-pad" style="padding:0 28px 16px">'
        f'<table role="presentation" cellpadding="0" cellspacing="0"><tr><td class="g-bg-{tone} g-card" width="26" height="26" '
        f'align="center" style="background:{_c(tone)};border-radius:13px;color:#ffffff;font-size:15px;font-weight:700;'
        f'line-height:26px">{ICONS[tone]}</td><td class="g-{tone}" style="padding-left:10px;font-size:19px;font-weight:700;'
        f'color:{_c(tone)}">{escape(r.headline)}</td></tr></table>'
        f'<div class="g-text" style="font-size:28px;font-weight:700;color:{_c("text")};margin-top:8px;line-height:1.25;'
        f'word-break:break-word">{escape(r.title)}</div>'
        + (
            f'<div class="g-muted" style="font-size:15px;color:{_c("muted")};margin-top:4px">{escape(r.subtitle)}</div>'
            if r.subtitle
            else ""
        )
        + "</td></tr>",
    ]
    if r.banner:
        parts.append(_pill(r.banner, tone))
    if r.reason:
        parts.append(_section("Why", _code(r.reason.splitlines()[:MAX_OUTPUT_LINES], top=0)))
    parts += [_failure(f) for f in r.failures]
    if r.more_failures:
        parts.append(_note(f"… and {_plural(r.more_failures, 'more failure')}: see the job."))
    if r.output_hidden and r.failures:
        parts.append(_note("Task output is left out of this notifier's mails."))
    if r.tiles:
        parts.append(_tiles(r.tiles))
    if r.summary:
        parts.append(
            _section(
                "Summary",
                f'<div class="g-text" style="font-size:15px;line-height:1.5;color:{_c("text")}">'
                f"{escape(r.summary)}</div>",
            )
        )
    if r.hosts:
        parts.append(_hosts_section(r.hosts))
    if r.changes:
        parts.append(_changes(r))
    if r.details:
        parts.append(_section("Details", _rows(r.details)))
    parts.append(_buttons(r.buttons))
    if r.why:
        settings = (
            (
                f'<br><a href="{escape(r.settings_url)}" class="g-muted" style="color:{_c("muted")};'
                f'text-decoration:underline">Notification settings</a>'
            )
            if r.settings_url
            else ""
        )
        parts.append(
            f'<tr><td class="g-pad" style="padding:0 28px 24px"><table role="presentation" width="100%" '
            f'cellpadding="0" cellspacing="0"><tr><td align="center" class="g-muted g-line-line" '
            f'style="border-top:1px solid {_c("line")};padding-top:16px;font-size:12px;line-height:1.6;'
            f'color:{_c("muted")}">{escape(r.why)}{settings}</td></tr></table></td></tr>'
        )
    preheader = r.banner or r.summary or r.reason or ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">'
        f"<title>{escape(r.subject)}</title>{_style_block()}</head>"
        f'<body class="g-bg-page" style="margin:0;padding:0;background:{_c("page")};font-family:{FONT}">'
        f'<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader[:200])}</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="g-bg-page" '
        f'style="background:{_c("page")}"><tr><td align="center" style="padding:20px 10px">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="g-bg-card g-line-line" '
        f'style="max-width:640px;background:{_c("card")};border:1px solid {_c("line")};border-radius:10px;'
        f'font-family:{FONT}">{"".join(parts)}</table></td></tr></table></body></html>'
    )


@dataclass
class Mail:
    subject: str
    text: str
    html: str


def of(r: Report, logo_src: str | None = None) -> Mail:
    return Mail(subject=r.subject, text=text(r), html=html(r, logo_src or f"cid:{LOGO_CID}"))


def render(session, n: m.Notification, notifier: m.Notifier, base_url: str | None, logo_src: str | None = None) -> Mail:
    return of(report(session, n, notifier, base_url), logo_src)


def data_uri_logo() -> str:
    import base64  # noqa: PLC0415

    return "data:image/png;base64," + base64.b64encode(logo()).decode()
