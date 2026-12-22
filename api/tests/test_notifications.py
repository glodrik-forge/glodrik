# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notifications: SMTP credentials, notifiers, subscriptions, the outbox filled with a job's changes, and
sending (docs: design/notifications.md). A fake SMTP server receives the mail; sending runs with a chosen
"now" (notifications.send_due), so nothing waits."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from fake_smtp import FakeSMTP
from glodrik_api.notifications import send_due
from glodrik_api.schedules import run_due
from test_access import world  # noqa: F401 - fixture
from test_library import namespace, tarball, upload
from test_resources import api, setup  # noqa: F401 - fixtures

LATER = datetime.now(UTC) + timedelta(minutes=5)  # past the wait for host summaries


@pytest.fixture
def smtp():
    server = FakeSMTP(login=("glodrik", "mail-pw"))
    yield server
    server.close()


@pytest.fixture
def notifier(api, smtp):
    """The organization's: attached to the organization as well as to a team's templates."""
    org = {"organization_id": api.team["organization_id"]}
    cred = api.post(
        "/credentials",
        {
            "name": f"mail-{datetime.now().timestamp()}",
            "kind": "smtp",
            "url": smtp.url,
            "username": "glodrik",
            "password": "mail-pw",
            **org,
        },
    )
    return api.post(
        "/notifiers",
        {
            "name": f"ops-{datetime.now().timestamp()}",
            "credential_id": cred["id"],
            "sender": "glodrik@example.com",
            "recipients": ["ops@example.com"],
            **org,
        },
    )


@pytest.fixture
def state(client):
    return client.app.state


def finish(client, worker, job, status="failed", **extra):
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": status, "rc": 2 if status == "failed" else 0, "scope": [], "event_count": 0, **extra},
    )
    assert r.status_code == 200, r.text


def mails(smtp, subject_part: str):
    return [msg for _, _, msg in smtp.messages if subject_part in msg["Subject"]]


def plain(msg) -> str:
    return msg.get_body(preferencelist=("plain",)).get_content().replace("\r\n", "\n")


def html_of(msg) -> str:
    return msg.get_body(preferencelist=("html",)).get_content()


def test_smtp_credentials(api):
    ok = api.post("/credentials", {"name": "smtp-a", "kind": "smtp", "url": "smtps://mail.example.com"})
    assert ok["url"] == "smtps://mail.example.com" and not ok["has_password"]
    for body in (
        {"url": "https://mail.example.com"},
        {"url": "smtp://mail.example.com/path"},
        {"url": "smtp://mail.example.com", "username": "u"},
        {},
    ):
        api.post("/credentials", {"name": "smtp-b", "kind": "smtp", **body}, expect=422)
    api.post("/credentials", {"name": "proxy-x", "kind": "proxy", "url": "smtp://x:25"}, expect=422)


def test_notifier_needs_an_smtp_credential(api, setup):
    machine = setup["deploy"]
    api.post("/notifiers", {"name": "x", "credential_id": machine["id"], "sender": "a@example.com"}, expect=422)
    cred = api.post("/credentials", {"name": "smtp-c", "kind": "smtp", "url": "smtp+insecure://relay:25"})
    api.post("/notifiers", {"name": "x", "credential_id": cred["id"], "sender": "not-an-address"}, expect=422)
    api.post(
        "/notifiers",
        {"name": "x", "credential_id": cred["id"], "sender": "a@example.com", "recipients": ["b@example.com", "nope"]},
        expect=422,
    )


def test_send_a_test(api, notifier, smtp):
    out = api.post(f"/notifiers/{notifier['id']}/test", {}, expect=200)
    assert out["status"] == "sent" and out["recipients"] == ["ops@example.com"]
    sender, rcpts, msg = smtp.messages[-1]
    assert (sender, rcpts, msg["Subject"]) == (
        "glodrik@example.com",
        ["ops@example.com"],
        "[Glodrik] Test notification",
    )
    smtp.fail = "mailbox busy"
    out = api.post(f"/notifiers/{notifier['id']}/test", {}, expect=200)
    assert out["status"] == "failed" and "mailbox busy" in out["last_error"]
    assert [n["status"] for n in api.get(f"/notifiers/{notifier['id']}/notifications")] == ["failed", "sent"]
    # The list counts the last 30 days' deliveries and where it's attached (the list's charts).
    listed = next(
        n for n in api.get(f"/notifiers?organization={notifier['organization_id']}") if n["id"] == notifier["id"]
    )
    assert listed["deliveries"] == {"sent": 1, "failed": 1, "pending": 0} and listed["use_count"] == 0
    # Its page's Recent changes.
    history = api.get(f"/notifiers/{notifier['id']}/history")
    assert [e["action"] for e in history["items"]][-1] == "notifier.created"


def test_jobs_with_a_notifier_attached(api, setup, notifier, smtp, client, worker, state):
    """Its Jobs tab: the jobs that ran with it attached, also those it sent nothing about (another event)."""
    t = setup["template"]
    assert api.get(f"/job-runs?notifier={notifier['id']}")["total"] == 0
    api.post(
        "/notification-subscriptions",
        {"notifier_id": notifier["id"], "scope_type": "template", "scope_id": t["id"], "events": ["failed"]},
    )
    ok = api.post(f"/templates/{t['id']}/launch", {})
    finish(client, worker, ok, status="successful")
    assert not [n for n in api.get(f"/notifiers/{notifier['id']}/notifications") if n["job_id"] == ok["id"]]
    assert [r["id"] for r in api.get(f"/job-runs?notifier={notifier['id']}")["items"]] == [ok["id"]]
    api.get(f"/job-runs?notifier={uuid.uuid4()}", expect=404)


def test_a_failed_job_on_a_template(api, setup, notifier, smtp, client, worker, state):
    t = setup["template"]
    sub = api.post(
        "/notification-subscriptions",
        {"notifier_id": notifier["id"], "scope_type": "template", "scope_id": t["id"], "events": ["failed"]},
    )
    assert sub["scope_name"] == t["name"] and sub["notifier_name"] == notifier["name"] and sub["editable"]
    # Attached twice to the same job (template and organization): one mail.
    api.post(
        "/notification-subscriptions",
        {
            "notifier_id": notifier["id"],
            "scope_type": "organization",
            "scope_id": t["team_id"] and api.get(f"/teams/{t['team_id']}")["organization_id"],
            "events": ["failed", "succeeded"],
        },
    )
    api.post(
        "/notification-subscriptions",
        {"notifier_id": notifier["id"], "scope_type": "template", "scope_id": t["id"], "events": ["started"]},
        expect=409,
    )
    job = api.post(f"/templates/{t['id']}/launch", {})
    finish(client, worker, job, error="the play failed")
    send_due(state, LATER)
    got = mails(smtp, f"#{job['number']}")
    assert len(got) == 1, [m["Subject"] for m in got]
    assert got[0]["Subject"] == f"[Glodrik] Failed: {t['name']} #{job['number']}"
    body = plain(got[0])
    assert "the play failed" in body and re.search(r"^Triggered by: .*admin", body, re.M)
    assert "the play failed" in html_of(got[0])
    logo = [p for p in got[0].walk() if p.get_content_type() == "image/png"]
    assert logo and logo[0]["Content-ID"] == "<logo@glodrik>" and 'src="cid:logo@glodrik"' in html_of(got[0])
    ok = api.post(f"/templates/{t['id']}/launch", {})
    finish(client, worker, ok, status="successful")
    send_due(state, LATER)
    assert mails(smtp, f"Succeeded: {t['name']} #{ok['number']}")
    for s_ in api.get(f"/notification-subscriptions?notifier={notifier['id']}"):
        api.delete(f"/notification-subscriptions/{s_['id']}")


def test_retries_then_gives_up(api, setup, notifier, smtp, client, worker, state):
    t = setup["template"]
    api.post(
        "/notification-subscriptions",
        {"notifier_id": notifier["id"], "scope_type": "template", "scope_id": t["id"], "events": ["started"]},
    )
    smtp.fail = "try later"
    job = api.post(f"/templates/{t['id']}/launch", {})
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    now = LATER
    for _ in range(4):
        send_due(state, now)
        now += timedelta(hours=1)
    n = [x for x in api.get(f"/notifiers/{notifier['id']}/notifications") if x["job_id"] == job["id"]][0]
    assert (n["status"], n["attempts"], n["event"]) == ("failed", 4, "started") and "try later" in n["last_error"]


def test_a_schedule_that_didnt_start(api, setup, notifier, smtp, state, client, worker):
    """Notifying the launcher: a schedule's runs have none, so whoever last changed the schedule."""
    t = setup["template"]
    api.patch(f"/templates/{t['id']}", {"survey": None})
    me = api.get("/me")
    api.patch(f"/users/{me['id']}", {"email": "changer@example.com"})
    api.patch(f"/notifiers/{notifier['id']}", {"notify_launcher": True})
    api.post(
        "/notification-subscriptions",
        {
            "notifier_id": notifier["id"],
            "scope_type": "template",
            "scope_id": t["id"],
            "events": ["not_started", "failed"],
        },
    )
    sch = api.post(
        "/schedules",
        {
            "name": "Nightly",
            "template_id": t["id"],
            "timezone": "UTC",
            "rule": {"frequency": "days", "start": "2030-01-01T03:00"},
        },
    )
    run_due(state, datetime(2030, 1, 1, 6, 0, tzinfo=UTC))  # missed
    send_due(state, datetime(2030, 1, 1, 6, 0, tzinfo=UTC))
    got = mails(smtp, "Schedule Nightly didn't start")
    assert got and "missed the run" in plain(got[-1]) and "Changed by" in plain(got[-1])
    assert "changer@example.com" in got[-1]["To"]
    run_due(state, datetime(2030, 1, 2, 3, 0, 5, tzinfo=UTC))
    job = api.get(f"/jobs/{api.get(f'/schedules/{sch["id"]}')['last_job']['id']}")
    finish(client, worker, job)
    send_due(state, LATER)
    assert any("changer@example.com" in m["To"] for m in mails(smtp, "Failed:"))
    api.delete(f"/schedules/{sch['id']}")


def test_the_librarys_jobs(api, admin, notifier, smtp, client, worker, state):
    """A namespace's imports and a remote source's syncs, each to its own place's notifiers."""
    ns = namespace(api)
    src = api.post(
        "/remote-sources",
        {"name": f"Hub {uuid.uuid4().hex[:8]}", "url": "https://galaxy.example.com/", "roles": [{"name": "acme.web"}]},
    )
    for kind, place in (("namespace", ns), ("remote_source", src)):
        sub = api.post(
            "/notification-subscriptions",
            {"notifier_id": notifier["id"], "scope_type": kind, "scope_id": place["id"], "events": ["failed"]},
        )
        assert sub["scope_name"] == place["name"]
        rows = api.get(f"/notification-subscriptions?scope_type={kind}&scope_id={place['id']}")
        assert [r["id"] for r in rows] == [sub["id"]]
        history = api.get(
            f"/{'namespaces' if kind == 'namespace' else 'remote-sources'}/{place['id']}/history?topic=notifications"
        )
        assert "notification_subscription.created" in {e["action"] for e in history["items"]}
    imported = upload(client, admin, ns["id"], tarball(ns["name"], "tools", "1.0.0"))
    imp = api.get(f"/jobs/{imported['import_job_id']}")
    finish(client, worker, imp, error="not a collection")
    sync = api.post(f"/remote-sources/{src['id']}/sync", {})
    finish(client, worker, sync, error="the server said no")
    other = api.post(f"/remote-sources/{src['id']}/sync", {})  # not attached to this one: only the source's own
    finish(client, worker, other, status="successful", library={"versions": [], "warnings": []})
    send_due(state, LATER)
    assert mails(smtp, f"#{imp['number']}") and mails(smtp, f"#{sync['number']}")
    assert not mails(smtp, f"#{other['number']}")
    for s_ in api.get(f"/notification-subscriptions?notifier={notifier['id']}"):
        api.delete(f"/notification-subscriptions/{s_['id']}")
    api.delete(f"/remote-sources/{src['id']}")


def test_subscribing_needs_edit_on_the_place(world, api, smtp):
    cred = api.post("/credentials", {"name": "mail", "kind": "smtp", "url": smtp.url, "organization_id": world["org"]})
    n = api.post(
        "/notifiers",
        {
            "name": "linux",
            "team_id": world["linux"],
            "credential_id": cred["id"],
            "sender": "g@example.com",
            "recipients": ["l@example.com"],
        },
    )
    body = {"notifier_id": n["id"], "scope_type": "template", "scope_id": world["t_top"], "events": ["failed"]}
    op, rw, ro = world["as"]["op"], world["as"]["rw"], world["as"]["ro"]
    assert op("POST", "/notification-subscriptions", body)[0] == 403
    code, sub = rw("POST", "/notification-subscriptions", body)
    assert code == 201
    code, subs = ro("GET", f"/notification-subscriptions?scope_type=template&scope_id={world['t_top']}")
    assert code == 200 and [x["id"] for x in subs] == [sub["id"]] and not subs[0]["editable"]
    assert (
        world["as"]["netrw"]("GET", f"/notification-subscriptions?scope_type=template&scope_id={world['t_top']}")[0]
        == 404
    )
    # Folder subscriptions cover their subfolders.
    code, _ = rw("POST", "/notification-subscriptions", {**body, "scope_type": "folder", "scope_id": world["patching"]})
    assert code == 201


def test_a_places_list_shows_whats_inherited(world, api, smtp):
    """With inherited, a place's list has the subscriptions above it too (organization, team, folders),
    read-only, after its own; those of other places aren't in it."""
    cred = api.post("/credentials", {"name": "mail", "kind": "smtp", "url": smtp.url, "organization_id": world["org"]})
    n = api.post(
        "/notifiers",
        {
            "name": "all",
            "organization_id": world["org"],
            "credential_id": cred["id"],
            "sender": "g@example.com",
            "recipients": ["l@example.com"],
        },
    )

    def sub(kind, sid, events):
        return api.post(
            "/notification-subscriptions",
            {
                "notifier_id": n["id"],
                "scope_type": kind,
                "scope_id": sid,
                "events": events,
            },
        )

    org = sub("organization", world["org"], ["failed"])
    team = sub("team", world["linux"], ["succeeded"])
    sub("team", world["network"], ["failed"])  # another team's: not Linux's
    own = sub("project", world["linux_proj"], ["started"])
    ro = world["as"]["ro"]
    code, rows = ro(
        "GET", f"/notification-subscriptions?scope_type=project&scope_id={world['linux_proj']}&inherited=true"
    )
    assert code == 200
    assert [(r["id"], r["inherited"]) for r in rows] == [(own["id"], False), (org["id"], True), (team["id"], True)]
    assert not any(r["editable"] for r in rows if r["inherited"])
    assert {r["scope_type"] for r in rows if r["inherited"]} == {"organization", "team"}
    # Without inherited, only its own; a template gets its folders' too.
    rows = api.get(f"/notification-subscriptions?scope_type=project&scope_id={world['linux_proj']}")
    assert [r["id"] for r in rows] == [own["id"]]
    folder = sub("folder", world["patching"], ["failed"])
    rows = api.get(f"/notification-subscriptions?scope_type=folder&scope_id={world['monthly']}&inherited=true")
    assert {r["id"] for r in rows} == {org["id"], team["id"], folder["id"]}


def test_task_output():
    from glodrik_api.mail import task_output

    res = {
        "cmd": ["/usr/sbin/sshd", "-t"],
        "rc": 255,
        "msg": "non-zero return code",
        "stderr": "/etc/ssh/sshd_config line 28: Bad configuration option: AllowUser",
    }
    assert task_output(res) == [
        "$ /usr/sbin/sshd -t",
        "/etc/ssh/sshd_config line 28: Bad configuration option: AllowUser",
        "Return code: 255",
    ]
    assert task_output({"censored": "the output has been hidden", "_ansible_no_log": True}) == [
        "(hidden: the task has no_log)"
    ]
    loop = {
        "results": [
            {"item": "a", "changed": False},
            {"item": "b", "failed": True, "msg": "no package b"},
            {"item": "c", "failed": True, "msg": "no package c"},
        ]
    }
    assert task_output(loop) == ["item: b", "no package b", "(and 1 more failed item)"]
    long = task_output({"rc": 1, "stderr": "\n".join(f"line {i}" for i in range(100))})
    assert len(long) == 19 and long[0] == "… 83 lines above" and long[-2] == "line 99" and long[-1] == "Return code: 1"
    assert task_output({"msg": {"a": 1}}) == ['{"a": 1}']


def test_a_detailed_failure_mail(api, setup, notifier, smtp, client, worker, state, valkey_client, settings):
    """Failed hosts grouped by task and output, the unreachable one, the changes, the details in the notifier's
    time zone; with include_output off, no output."""
    from test_jobs import send_events, wait_for
    from test_summaries import ev, summarize_all

    t = setup["template"]
    api.patch(f"/notifiers/{notifier['id']}", {"timezone": "Europe/Vienna"})
    api.patch(f"/notifiers/{notifier['id']}", {"timezone": "Mars/Olympus"}, expect=422)
    api.post(
        "/notification-subscriptions",
        {"notifier_id": notifier["id"], "scope_type": "template", "scope_id": t["id"], "events": ["failed"]},
    )
    sshd = {
        "cmd": ["/usr/sbin/sshd", "-t"],
        "rc": 255,
        "msg": "non-zero return code",
        "stderr": "line 28: Bad configuration option: AllowUser",
    }
    events = [
        ev(1, "playbook_on_start"),
        ev(2, "playbook_on_play_start"),
        ev(3, "runner_on_ok", "web1", "Configure sshd", "u1", "ansible.builtin.template", res={"changed": True}),
        ev(4, "runner_on_ok", "web2", "Configure sshd", "u1", "ansible.builtin.template", res={"changed": True}),
        ev(5, "runner_on_ok", "web3", "Configure sshd", "u1", "ansible.builtin.template", res={"changed": False}),
        ev(6, "runner_on_unreachable", "db1", "Configure sshd", "u1", None, res={"msg": "Connection timed out"}),
        ev(7, "runner_on_failed", "web1", "Validate SSH configuration", "u2", "ansible.builtin.command", res=sshd),
        ev(8, "runner_on_failed", "web2", "Validate SSH configuration", "u2", "ansible.builtin.command", res=sshd),
        ev(9, "runner_on_ok", "web3", "Validate SSH configuration", "u2", "ansible.builtin.command", res={}),
        {
            "counter": 10,
            "event": "playbook_on_stats",
            "stdout": "",
            "event_data": {
                "ok": {"web1": 1, "web2": 1, "web3": 2},
                "changed": {"web1": 1, "web2": 1},
                "failures": {"web1": 1, "web2": 1},
                "dark": {"db1": 1},
                "skipped": {},
                "ignored": {},
                "rescued": {},
                "processed": {"web1": 1, "web2": 1, "web3": 1, "db1": 1},
            },
        },
    ]
    job = api.post(f"/templates/{t['id']}/launch", {})
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    send_events(valkey_client, settings, job["id"], events)
    wait_for(lambda: len(api.get(f"/jobs/{job['id']}/events")) == len(events))
    client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": "failed", "rc": 2, "scope": [], "event_count": len(events)},
    )
    summarize_all(state.sessions)
    send_due(state, LATER)
    msg = mails(smtp, f"#{job['number']}")[-1]
    body, page = plain(msg), html_of(msg)
    assert "2 hosts failed · 1 unreachable · 1 ok" in body
    assert "Failed task: Validate SSH configuration\n  Hosts:    web1, web2\n  Location: site.yml:8" in body
    assert "  | $ /usr/sbin/sshd -t\n  | line 28: Bad configuration option: AllowUser\n  | Return code: 255" in body
    assert "Unreachable: Configure sshd\n  Hosts:    db1" in body and "Connection timed out" in body
    assert "Configure sshd: changed on 2 hosts" in body
    assert "Hosts: 1 unchanged, 0 changed, 2 failed, 1 unreachable" in body
    assert "CET" in body or "CEST" in body
    assert f"attached to the template {t['name']}" in body
    assert "Bad configuration option: AllowUser" in page and "Validate SSH configuration" in page
    preview = api.get(f"/notifiers/{notifier['id']}/preview?job_id={job['id']}")
    assert preview["subject"] == msg["Subject"] and 'src="data:image/png;base64,' in preview["html"]
    api.patch(f"/notifiers/{notifier['id']}", {"include_output": False})
    preview = api.get(f"/notifiers/{notifier['id']}/preview?job_id={job['id']}")
    assert "AllowUser" not in preview["text"] and "left out" in preview["text"]
    assert "Test notification" in api.get(f"/notifiers/{notifier['id']}/preview")["subject"]
    assert preview["links"] is bool(state.settings.public_url)
    assert ("View full job output" in preview["text"]) is bool(state.settings.public_url)
    # With Glodrik's address: the button to the failed tasks, links to the full output and the host results.
    from sqlalchemy import select

    from glodrik_api import mail
    from glodrik_api import models as m

    with state.sessions() as session:
        n = session.scalars(select(m.Notification).where(m.Notification.job_id == job["id"])).first()
        out = mail.render(session, n, session.get(m.Notifier, n.notifier_id), "https://glodrik.example.com/")
    at = f"https://glodrik.example.com/jobs/{job['id']}"
    for line in (
        f"View failed tasks: {at}?status=failed&status=unreachable",
        f"View full job output: {at}",
        f"View host results: {at}?tab=hosts",
        f"Notification settings: https://glodrik.example.com/notifications?notifier={notifier['id']}",
    ):
        assert line in out.text, out.text
    assert f'href="{at}"' in out.html and "View full job output" in out.html
    for s_ in api.get(f"/notification-subscriptions?notifier={notifier['id']}"):
        api.delete(f"/notification-subscriptions/{s_['id']}")


@pytest.fixture
def fake_teams(monkeypatch):
    from fake_teams import FakeTeams
    from glodrik_api import teams

    server = FakeTeams()
    monkeypatch.setattr(teams, "ALLOW_HTTP_HOSTS", {"127.0.0.1"})
    teams._tokens.clear()
    yield server
    server.close()


def test_teams_webhook_urls(api):
    from glodrik_api.teams import check_webhook_url

    good = "https://prod-12.westeurope.logic.azure.com:443/workflows/abc/triggers/manual/paths/invoke?sig=x"
    assert check_webhook_url(good) is None
    assert (
        check_webhook_url(
            "https://default1234.56.environment.api.powerplatform.com:443/powerautomate/automations/direct/workflows/abc?sig=x"
        )
        is None
    )
    for bad in (
        "http://prod-12.westeurope.logic.azure.com/x",
        "https://intranet.example.com/hook",
        "https://logic.azure.com.example.com/x",
        "https://user:pw@prod-1.logic.azure.com/x",
    ):
        assert check_webhook_url(bad) is not None, bad
    n = api.post("/notifiers", {"name": f"teams-{datetime.now().timestamp()}", "kind": "teams", "webhook_url": good})
    assert (n["kind"], n["has_webhook_url"], n["webhook_host"], n["credential_id"]) == (
        "teams",
        True,
        "prod-12.westeurope.logic.azure.com",
        None,
    )
    assert "sig=x" not in str(api.get(f"/notifiers/{n['id']}"))
    api.post(
        "/notifiers", {"name": "t2", "kind": "teams", "webhook_url": "https://intranet.example.com/hook"}, expect=422
    )
    api.post("/notifiers", {"name": "t2", "kind": "teams"}, expect=422)
    api.post(
        "/notifiers", {"name": "t2", "kind": "teams", "webhook_url": good, "recipients": ["a@example.com"]}, expect=422
    )
    api.patch(f"/notifiers/{n['id']}", {"webhook_url": "https://intranet.example.com/hook"}, expect=422)
    api.delete(f"/notifiers/{n['id']}")


def test_entra_credentials(api):
    tenant = "https://login.microsoftonline.com/contoso.onmicrosoft.com"
    client = "11111111-2222-3333-4444-555555555555"
    ok = api.post(
        "/credentials", {"name": "entra-a", "kind": "entra", "url": tenant, "username": client, "password": "s"}
    )
    assert (ok["url"], ok["username"], ok["has_password"]) == (tenant, client, True)
    for body in (
        {"url": "https://evil.example.com/x", "username": client, "password": "s"},
        {"url": tenant, "username": "not-a-guid", "password": "s"},
        {"url": tenant, "username": client},
    ):
        api.post("/credentials", {"name": "entra-b", "kind": "entra", **body}, expect=422)
    api.delete(f"/credentials/{ok['id']}")


def test_a_teams_card(api, setup, client, worker, state, fake_teams, monkeypatch, valkey_client, settings):
    """A failed job's card: the failed task with its host, location and output; the counts; Entra's token
    when the notifier has an app; Teams' refusal recorded with a hint."""
    from fake_teams import texts
    from glodrik_api import teams
    from test_jobs import send_events, wait_for
    from test_summaries import ev, summarize_all

    t = setup["template"]
    n = api.post(
        "/notifiers", {"name": f"teams-{datetime.now().timestamp()}", "kind": "teams", "webhook_url": fake_teams.url}
    )
    out = api.post(f"/notifiers/{n['id']}/test", {}, expect=200)
    assert out["status"] == "sent", out
    path, headers, body = fake_teams.posts[-1]
    assert path.endswith("sig=secret-sig") and "Authorization" not in headers
    content = body["attachments"][0]["content"]
    assert body["type"] == "message" and content["type"] == "AdaptiveCard" and "ℹ Test notification" in texts(content)

    api.post(
        "/notification-subscriptions",
        {"notifier_id": n["id"], "scope_type": "template", "scope_id": t["id"], "events": ["failed"]},
    )
    sshd = {
        "cmd": ["/usr/sbin/sshd", "-t"],
        "rc": 255,
        "msg": "non-zero return code",
        "stderr": "line 28: Bad configuration option: AllowUser",
    }
    events = [
        ev(1, "playbook_on_start"),
        ev(2, "playbook_on_play_start"),
        ev(
            3,
            "runner_on_failed",
            "web1",
            "linux_baseline : Validate SSH configuration",
            "u2",
            "ansible.builtin.command",
            res=sshd,
        ),
        {
            "counter": 4,
            "event": "playbook_on_stats",
            "stdout": "",
            "event_data": {
                "ok": {},
                "changed": {},
                "failures": {"web1": 1},
                "dark": {},
                "skipped": {},
                "ignored": {},
                "rescued": {},
                "processed": {"web1": 1},
            },
        },
    ]
    job = api.post(f"/templates/{t['id']}/launch", {})
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    send_events(valkey_client, settings, job["id"], events)
    wait_for(lambda: len(api.get(f"/jobs/{job['id']}/events")) == len(events))
    client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": "failed", "rc": 2, "scope": [], "event_count": len(events)},
    )
    summarize_all(state.sessions)
    send_due(state, LATER)
    card = fake_teams.posts[-1][2]["attachments"][0]["content"]
    words = texts(card)
    for expected in (
        "✖ Job failed",
        t["name"],
        "Failed task",
        "linux_baseline : Validate SSH configuration",
        "web1",
        "site.yml:8",
        "$ /usr/sbin/sshd -t",
        "line 28: Bad configuration option: AllowUser",
        "1 failed",
    ):
        assert expected in words, (expected, words)
    assert fake_teams.posts[-1][2]["summary"] == f"Failed: {t['name']} #{job['number']}"
    assert len(json.dumps(card)) < 28000  # Teams' limit for a message
    preview = api.get(f"/notifiers/{n['id']}/preview?job_id={job['id']}")
    assert preview["card"]["type"] == "AdaptiveCard"

    # A trigger limited to the tenant: the Entra app's token, cached.
    cred = api.post(
        "/credentials",
        {
            "name": f"entra-{datetime.now().timestamp()}",
            "kind": "entra",
            "url": "https://login.microsoftonline.com/contoso.onmicrosoft.com",
            "username": "11111111-2222-3333-4444-555555555555",
            "password": "app-secret",
        },
    )
    monkeypatch.setattr(
        teams,
        "request_token",
        lambda authority, client_id, secret: teams.__dict__["_real_request_token"](
            fake_teams.base + "/contoso", client_id, secret
        ),
    )
    api.patch(f"/notifiers/{n['id']}", {"credential_id": cred["id"]})
    for _ in range(2):
        assert api.post(f"/notifiers/{n['id']}/test", {}, expect=200)["status"] == "sent"
    token_calls = [p for p in fake_teams.posts if p[0].endswith("/oauth2/v2.0/token")]
    assert len(token_calls) == 1 and token_calls[0][2]["scope"] == "https://service.flow.microsoft.com//.default"
    assert token_calls[0][2]["grant_type"] == "client_credentials"
    assert fake_teams.posts[-1][1]["Authorization"] == "Bearer flow-token"

    fake_teams.status = 403
    out = api.post(f"/notifiers/{n['id']}/test", {}, expect=200)
    assert out["status"] == "failed" and "403" in out["last_error"] and "doesn't accept this app" in out["last_error"]
    for s_ in api.get(f"/notification-subscriptions?notifier={n['id']}"):
        api.delete(f"/notification-subscriptions/{s_['id']}")
    api.delete(f"/notifiers/{n['id']}")


def test_slack_webhook_urls(api):
    from glodrik_api.slack import check_webhook_url, webhook_host

    good = "https://hooks.slack.com/services/T0001/B0002/abcdefSECRET"
    assert check_webhook_url(good) is None and webhook_host(good) == "hooks.slack.com/T0001"
    for bad in (
        "http://hooks.slack.com/services/T/B/X",
        "https://hooks.slack.com.evil.example/services/T/B/X",
        "https://hooks.slack.com/workflows/T/A/1/x",
        "https://intranet.example.com/services/T/B/X",
        "https://hooks.slack.com:8443/services/T/B/X",
    ):
        assert check_webhook_url(bad) is not None, bad
    n = api.post("/notifiers", {"name": f"slack-{datetime.now().timestamp()}", "kind": "slack", "webhook_url": good})
    assert (n["kind"], n["has_webhook_url"], n["webhook_host"]) == ("slack", True, "hooks.slack.com/T0001")
    assert "SECRET" not in str(api.get(f"/notifiers/{n['id']}"))
    # A Teams URL isn't a Slack one, and Slack notifiers have no credential.
    api.patch(
        f"/notifiers/{n['id']}", {"webhook_url": "https://prod-1.westeurope.logic.azure.com/workflows/x"}, expect=422
    )
    cred = api.post(
        "/credentials",
        {
            "name": f"entra-{datetime.now().timestamp()}",
            "kind": "entra",
            "url": "https://login.microsoftonline.com/contoso.onmicrosoft.com",
            "username": "11111111-2222-3333-4444-555555555555",
            "password": "s",
        },
    )
    api.patch(f"/notifiers/{n['id']}", {"credential_id": cred["id"]}, expect=422)
    api.delete(f"/notifiers/{n['id']}")
    api.delete(f"/credentials/{cred['id']}")


def test_a_slack_message(api, setup, client, worker, state, fake_teams, monkeypatch, valkey_client, settings):
    """A failed job's message: the failed task, its host, location and output as rich text (not mrkdwn: the
    task's * and _ stay), the counts, the links; Slack's error codes recorded with a hint."""
    from glodrik_api import slack
    from test_jobs import send_events, wait_for
    from test_summaries import ev, summarize_all

    monkeypatch.setattr(slack, "ALLOW_HTTP_HOSTS", {"127.0.0.1"})
    url = f"{fake_teams.base}/services/T0001/B0002/secret"
    n = api.post("/notifiers", {"name": f"slack-{datetime.now().timestamp()}", "kind": "slack", "webhook_url": url})
    out = api.post(f"/notifiers/{n['id']}/test", {}, expect=200)
    assert out["status"] == "sent" and out["recipients"] == ["Slack (127.0.0.1/T0001)"], out
    body = fake_teams.posts[-1][2]
    assert body["text"] == "Test notification" and body["blocks"][0]["type"] == "header"

    t = setup["template"]
    api.post(
        "/notification-subscriptions",
        {"notifier_id": n["id"], "scope_type": "template", "scope_id": t["id"], "events": ["failed"]},
    )
    res = {"cmd": "grep -c '*_x' /etc/hosts", "rc": 1, "msg": "non-zero return code", "stderr": "<no match> for *_x"}
    events = [
        ev(1, "playbook_on_start"),
        ev(2, "playbook_on_play_start"),
        ev(3, "runner_on_failed", "web1", "check *_x_* entries", "u2", "ansible.builtin.shell", res=res),
        {
            "counter": 4,
            "event": "playbook_on_stats",
            "stdout": "",
            "event_data": {
                "ok": {},
                "changed": {},
                "failures": {"web1": 1},
                "dark": {},
                "skipped": {},
                "ignored": {},
                "rescued": {},
                "processed": {"web1": 1},
            },
        },
    ]
    job = api.post(f"/templates/{t['id']}/launch", {})
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    send_events(valkey_client, settings, job["id"], events)
    wait_for(lambda: len(api.get(f"/jobs/{job['id']}/events")) == len(events))
    client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": "failed", "rc": 2, "scope": [], "event_count": len(events)},
    )
    summarize_all(state.sessions)
    send_due(state, LATER)
    body = fake_teams.posts[-1][2]
    assert body["text"] == f"Failed: {t['name']} #{job['number']}"
    blocks = body["blocks"]
    assert blocks[0]["text"]["text"] == f":x: Job failed: {t['name']}" and len(blocks) <= 50
    rich = [e for b in blocks if b["type"] == "rich_text" for e in b["elements"]]
    texts = [x["text"] for e in rich for x in e["elements"]]
    assert "check *_x_* entries" in texts and "web1" in texts and "site.yml:8" in texts
    pre = [e for e in rich if e["type"] == "rich_text_preformatted"][0]["elements"][0]["text"]
    assert pre == "$ grep -c '*_x' /etc/hosts\n<no match> for *_x\nReturn code: 1"
    hosts = next(
        b["text"]["text"] for b in blocks if b["type"] == "section" and b["text"]["text"].startswith("*Hosts:*")
    )
    assert ":red_circle: 1 failed" in hosts
    assert api.get(f"/notifiers/{n['id']}/preview?job_id={job['id']}")["slack"]["blocks"] == blocks

    fake_teams.status, fake_teams.error = 403, "invalid_token"
    out = api.post(f"/notifiers/{n['id']}/test", {}, expect=200)
    assert (
        out["status"] == "failed"
        and out["last_error"]
        == "Slack answered 403 invalid_token (the app was removed, or the webhook revoked: add a new webhook)"
    )
    for s_ in api.get(f"/notification-subscriptions?notifier={n['id']}"):
        api.delete(f"/notification-subscriptions/{s_['id']}")
    api.delete(f"/notifiers/{n['id']}")


def test_history_of_schedules_and_notifications(api, setup, notifier):
    """A page's Schedules and Notifications tabs show their changes (history?topic=), the organization's only its own."""  # noqa: E501
    t = api.post(
        "/templates",
        {
            "name": f"topics-{datetime.now().timestamp()}",
            "playbook": "site.yml",
            "limit": "all",
            "project_id": setup["project"]["id"],
            "inventory_id": setup["inv"]["id"],
            "execution_environment_id": setup["template"]["execution_environment_id"],
        },
    )
    sch = api.post(
        "/schedules",
        {
            "name": "Nightly",
            "template_id": t["id"],
            "timezone": "UTC",
            "rule": {"frequency": "days", "start": "2030-01-01T03:00"},
        },
    )
    api.patch(f"/schedules/{sch['id']}", {"enabled": False})
    sub = api.post(
        "/notification-subscriptions",
        {"notifier_id": notifier["id"], "scope_type": "template", "scope_id": t["id"], "events": ["failed"]},
    )

    def actions(topic):
        return [e["action"] for e in api.get(f"/templates/{t['id']}/history?topic={topic}")["items"]]

    assert actions("schedules") == ["schedule.updated", "schedule.created"]
    assert actions("notifications") == ["notification_subscription.created"]
    # Named by the notifier and where it's attached, not by the subscription's id.
    entry = api.get(f"/templates/{t['id']}/history?topic=notifications")["items"][0]
    assert entry["object_name"] == f"{notifier['name']} on template {t['name']}"
    api.delete(f"/notification-subscriptions/{sub['id']}")
    entry = api.get(f"/templates/{t['id']}/history?topic=notifications")["items"][0]
    assert entry["action"] == "notification_subscription.deleted" and entry["object_name"].startswith(notifier["name"])
    assert actions("access") == []
    org = api.get(f"/teams/{t['team_id']}")["organization_id"] if t["team_id"] else t["organization_id"]
    mine = api.post(
        "/notification-subscriptions",
        {"notifier_id": notifier["id"], "scope_type": "organization", "scope_id": org, "events": ["failed"]},
    )
    ids = [e["object_id"] for e in api.get(f"/organizations/{org}/history?topic=notifications&limit=100")["items"]]
    assert mine["id"] in ids and sub["id"] not in ids
