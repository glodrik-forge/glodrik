"""Notifications: SMTP credentials, notifiers, subscriptions, the outbox filled with a job's changes, and
sending (docs: design/notifications.md). A fake SMTP server receives the mail; sending runs with a chosen
"now" (notifications.send_due), so nothing waits."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from fake_smtp import FakeSMTP
from glodrik_api.notifications import send_due
from glodrik_api.schedules import run_due
from test_access import world  # noqa: F401 - fixture
from test_resources import api, setup  # noqa: F401 - fixtures

LATER = datetime.now(UTC) + timedelta(minutes=5)  # past the wait for host summaries


@pytest.fixture
def smtp():
    server = FakeSMTP(login=("glodrik", "mail-pw"))
    yield server
    server.close()


@pytest.fixture
def notifier(api, smtp):
    cred = api.post("/credentials", {"name": f"mail-{datetime.now().timestamp()}", "kind": "smtp", "url": smtp.url,
                                     "username": "glodrik", "password": "mail-pw"})
    return api.post("/notifiers", {"name": f"ops-{datetime.now().timestamp()}", "credential_id": cred["id"],
                                   "sender": "glodrik@example.com", "recipients": ["ops@example.com"]})


@pytest.fixture
def state(client):
    return client.app.state


def finish(client, worker, job, status="failed", **extra):
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    r = client.post(f"/api/internal/jobs/{job['id']}/finish", headers=worker,
                    json={"status": status, "rc": 2 if status == "failed" else 0, "scope": [], "event_count": 0, **extra})
    assert r.status_code == 200, r.text


def mails(smtp, subject_part: str):
    return [msg for _, _, msg in smtp.messages if subject_part in msg["Subject"]]


def test_smtp_credentials(api):
    ok = api.post("/credentials", {"name": "smtp-a", "kind": "smtp", "url": "smtps://mail.example.com"})
    assert ok["url"] == "smtps://mail.example.com" and not ok["has_password"]
    for body in ({"url": "https://mail.example.com"}, {"url": "smtp://mail.example.com/path"},
                 {"url": "smtp://mail.example.com", "username": "u"}, {}):
        api.post("/credentials", {"name": "smtp-b", "kind": "smtp", **body}, expect=422)
    api.post("/credentials", {"name": "proxy-x", "kind": "proxy", "url": "smtp://x:25"}, expect=422)


def test_notifier_needs_an_smtp_credential(api, setup):
    machine = setup["deploy"]
    api.post("/notifiers", {"name": "x", "credential_id": machine["id"], "sender": "a@example.com"}, expect=422)
    cred = api.post("/credentials", {"name": "smtp-c", "kind": "smtp", "url": "smtp+insecure://relay:25"})
    api.post("/notifiers", {"name": "x", "credential_id": cred["id"], "sender": "not-an-address"}, expect=422)
    api.post("/notifiers", {"name": "x", "credential_id": cred["id"], "sender": "a@example.com",
                            "recipients": ["b@example.com", "nope"]}, expect=422)


def test_send_a_test(api, notifier, smtp):
    out = api.post(f"/notifiers/{notifier['id']}/test", {}, expect=200)
    assert out["status"] == "sent" and out["recipients"] == ["ops@example.com"]
    sender, rcpts, msg = smtp.messages[-1]
    assert (sender, rcpts, msg["Subject"]) == ("glodrik@example.com", ["ops@example.com"], "[Glodrik] Test notification")
    smtp.fail = "mailbox busy"
    out = api.post(f"/notifiers/{notifier['id']}/test", {}, expect=200)
    assert out["status"] == "failed" and "mailbox busy" in out["last_error"]
    assert [n["status"] for n in api.get(f"/notifiers/{notifier['id']}/notifications")] == ["failed", "sent"]


def test_a_failed_job_on_a_template(api, setup, notifier, smtp, client, worker, state):
    t = setup["template"]
    sub = api.post("/notification-subscriptions", {"notifier_id": notifier["id"], "scope_type": "template",
                                                    "scope_id": t["id"], "events": ["failed"]})
    assert sub["scope_name"] == t["name"] and sub["notifier_name"] == notifier["name"] and sub["editable"]
    # Attached twice to the same job (template and organization): one mail.
    api.post("/notification-subscriptions", {"notifier_id": notifier["id"], "scope_type": "organization",
                                             "scope_id": t["team_id"] and api.get(f"/teams/{t['team_id']}")["organization_id"],
                                             "events": ["failed", "succeeded"]})
    api.post("/notification-subscriptions", {"notifier_id": notifier["id"], "scope_type": "template",
                                             "scope_id": t["id"], "events": ["started"]}, expect=409)
    job = api.post(f"/templates/{t['id']}/launch", {})
    finish(client, worker, job, error="the play failed")
    send_due(state, LATER)
    got = mails(smtp, f"#{job['number']}")
    assert len(got) == 1, [m["Subject"] for m in got]
    assert got[0]["Subject"] == f"[Glodrik] Failed: {t['name']} #{job['number']}"
    body = got[0].get_content()
    assert "Error: the play failed" in body and "Started by:  admin" in body
    ok = api.post(f"/templates/{t['id']}/launch", {})
    finish(client, worker, ok, status="successful")
    send_due(state, LATER)
    assert mails(smtp, f"Succeeded: {t['name']} #{ok['number']}")
    for s_ in api.get(f"/notification-subscriptions?notifier={notifier['id']}"):
        api.delete(f"/notification-subscriptions/{s_['id']}")


def test_retries_then_gives_up(api, setup, notifier, smtp, client, worker, state):
    t = setup["template"]
    api.post("/notification-subscriptions", {"notifier_id": notifier["id"], "scope_type": "template",
                                             "scope_id": t["id"], "events": ["started"]})
    smtp.fail = "try later"
    job = api.post(f"/templates/{t['id']}/launch", {})
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    now = LATER
    for _ in range(4):
        send_due(state, now)
        now += timedelta(hours=1)
    n = [x for x in api.get(f"/notifiers/{notifier['id']}/notifications") if x["job_id"] == job["id"]][0]
    assert (n["status"], n["attempts"], n["event"]) == ("failed", 4, "started") and "try later" in n["last_error"]


def test_a_schedule_that_didnt_start(api, setup, notifier, smtp, state):
    t = setup["template"]
    api.patch(f"/templates/{t['id']}", {"survey": None})
    api.post("/notification-subscriptions", {"notifier_id": notifier["id"], "scope_type": "template",
                                             "scope_id": t["id"], "events": ["not_started"]})
    sch = api.post("/schedules", {"name": "Nightly", "template_id": t["id"], "timezone": "UTC",
                                  "rule": {"frequency": "days", "start": "2030-01-01T03:00"}})
    run_due(state, datetime(2030, 1, 1, 6, 0, tzinfo=UTC))  # missed
    send_due(state, datetime(2030, 1, 1, 6, 0, tzinfo=UTC))
    got = mails(smtp, "Schedule Nightly didn't start")
    assert got and "missed the run" in got[-1].get_content()
    api.delete(f"/schedules/{sch['id']}")


def test_subscribing_needs_edit_on_the_place(world, api, smtp):
    cred = api.post("/credentials", {"name": "mail", "kind": "smtp", "url": smtp.url, "organization_id": world["org"]})
    n = api.post("/notifiers", {"name": "linux", "team_id": world["linux"], "credential_id": cred["id"],
                                "sender": "g@example.com", "recipients": ["l@example.com"]})
    body = {"notifier_id": n["id"], "scope_type": "template", "scope_id": world["t_top"], "events": ["failed"]}
    op, rw, ro = world["as"]["op"], world["as"]["rw"], world["as"]["ro"]
    assert op("POST", "/notification-subscriptions", body)[0] == 403
    code, sub = rw("POST", "/notification-subscriptions", body)
    assert code == 201
    code, subs = ro("GET", f"/notification-subscriptions?scope_type=template&scope_id={world['t_top']}")
    assert code == 200 and [x["id"] for x in subs] == [sub["id"]] and not subs[0]["editable"]
    assert world["as"]["netrw"]("GET", f"/notification-subscriptions?scope_type=template&scope_id={world['t_top']}")[0] == 404
    # Folder subscriptions cover their subfolders.
    code, _ = rw("POST", "/notification-subscriptions", {**body, "scope_type": "folder", "scope_id": world["patching"]})
    assert code == 201
