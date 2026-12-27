# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik on two versions at once (versions.py): compatible workers, the level, its hosts on the topology, the
version header, and jobs whose queue entry a Valkey failover lost."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text

from conftest import VERSION, throwaway_database
from glodrik_api import dispatch, queue, topology, versions
from glodrik_api import models as m
from test_resources import api, setup, uid  # noqa: F401 - fixtures


def test_release():
    assert versions.release("0.2.4") == (0, 2, 4)
    assert versions.release("0.2.4rc1") == (0, 2, 4)
    assert versions.release("0.2.4.dev3+g1234abc") == (0, 2, 4)
    assert versions.release("unknown") is None
    assert versions.release(None) is None


def test_compatible(monkeypatch):
    monkeypatch.setattr(versions, "COMPATIBLE_FROM", "0.2.4")
    monkeypatch.setattr(topology, "version", lambda: "0.2.5")
    assert versions.compatible("0.2.4")
    assert versions.compatible("0.2.6")  # the next release's worker, during its rolling update
    assert not versions.compatible("0.2.3")
    assert not versions.compatible("unknown")
    # Between releases the code names the last release, older than COMPATIBLE_FROM: its own workers still count.
    monkeypatch.setattr(topology, "version", lambda: "0.2.3")
    assert versions.compatible("0.2.3")


@pytest.fixture
def old_host(client):
    """An API host on an older release than this one, seen an hour ago; forgotten afterwards."""
    name = f"old-{uid()}"
    major, minor, patch = versions.own()
    older = f"{major}.{minor - 1 if minor else 0}.{patch}" if minor else f"{major}.0.0"
    with client.app.state.sessions() as s:
        s.add(m.ApiHost(name=name, version=older, seen_at=datetime.now(UTC) - timedelta(hours=1)))
        s.commit()
    yield name, older
    with client.app.state.sessions() as s:
        if (host := s.get(m.ApiHost, name)) is not None:
            s.delete(host)
            s.commit()


def test_the_level_waits_for_the_last_host(client, api, old_host):  # noqa: F811
    name, older = old_host
    sessions = client.app.state.sessions
    with sessions() as s:
        assert versions.text(versions.level(s)) == versions.text(versions.release(older))
        with pytest.raises(HTTPException) as e:
            versions.require(s, VERSION, "Something new")
    assert e.value.status_code == 409
    assert e.value.detail == f"Something new: available once all hosts run Glodrik {VERSION} ({name} not yet)"
    assert api.get("/about")["level"] == versions.text(versions.release(older))

    topo = api.get("/topology")
    assert topo["level"] == versions.text(versions.release(older))
    listed = next(h for h in topo["hosts"] if h["name"] == name)
    assert (listed["kind"], listed["version"], listed["online"]) == ("api", older, False)
    assert next(h for h in topo["hosts"] if h["name"] == topology.HOST)["online"]

    # Gone for good: forgotten, it no longer holds the level back.
    api.delete(f"/api-hosts/{name}")
    api.delete(f"/api-hosts/{name}", expect=404)
    with sessions() as s:
        versions.require(s, VERSION, "Something new")
        # Hosts not seen for LEVEL_DAYS don't count either.
        s.add(m.ApiHost(name=name, version=older, seen_at=datetime.now(UTC) - timedelta(days=versions.LEVEL_DAYS + 1)))
        s.commit()
        versions.require(s, VERSION, "Something new")


def test_an_update_waits_for_hosts_too_old(client, old_host, monkeypatch):  # noqa: F811
    """check-update: the installer updates no host while another runs a release older than COMPATIBLE_FROM; the
    host being updated doesn't count."""
    from glodrik_api.__main__ import check_update

    name, older = old_host
    monkeypatch.setattr(versions, "COMPATIBLE_FROM", VERSION)
    with client.app.state.sessions() as s:
        assert name in {h.name for h in versions.incompatible(s, set())}
        assert name not in {h.name for h in versions.incompatible(s, {name})}
    with pytest.raises(SystemExit) as e:
        check_update([])
    assert f"{name} ({older})" in str(e.value)
    # The previous release works beside this one.
    monkeypatch.setattr(versions, "COMPATIBLE_FROM", older)
    with client.app.state.sessions() as s:
        assert name not in {h.name for h in versions.incompatible(s, set())}


def test_check_update_before_the_migration(settings, monkeypatch):
    """The installer runs the new release's check-update before its migration: on the oldest schema with API hosts."""
    from glodrik_api.__main__ import check_update

    with throwaway_database("7d2f4b9c1e63") as url:
        engine = create_engine(url)
        with engine.begin() as c:
            c.execute(text("INSERT INTO api_hosts (name, version, seen_at) VALUES ('other', '0.0.1', now())"))
            c.execute(
                text(
                    "INSERT INTO workers (id, name, role, version, self_heal, self_heal_minutes, running, state, "
                    "last_seen_at) "
                    "VALUES (gen_random_uuid(), 'other-worker', 'all', '0.0.1', false, 5, 0, 'online', now())"
                )
            )
        engine.dispose()
        monkeypatch.setenv("GLODRIK_DATABASE_URL", url)
        check_update(["other", "other-worker"])
        with pytest.raises(SystemExit) as e:
            check_update([])
        assert "other (0.0.1), other-worker (0.0.1)" in str(e.value)


def test_this_hosts_version_is_recorded(client):
    st = client.app.state
    topology.Heartbeat(st.valkey, st.keys, [], st.sessions).record()
    with st.sessions() as s:
        host = s.get(m.ApiHost, topology.HOST)
        assert host.version == VERSION
        assert host.seen_at > datetime.now(UTC) - timedelta(minutes=1)


def test_responses_name_the_apis_version(client):
    assert client.get("/api/health").headers["X-Glodrik-Version"] == VERSION


def test_a_lost_queue_entry_is_sent_again(api, client, setup):  # noqa: F811
    """A job assigned to a worker whose queue no longer has it (lost in a Valkey failover) goes on it again; one
    still on it doesn't."""
    st = client.app.state
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    worker = job["assigned_worker"]
    assert job["id"] in queue.queued(st.valkey, st.keys, worker)
    key = st.keys.worker(worker)
    lost = [i for i, fields in st.valkey.xrange(key) if fields[b"job_id"].decode() == job["id"]]
    st.valkey.xdel(key, *lost)
    assert job["id"] not in queue.queued(st.valkey, st.keys, worker)

    # Just assigned, it's left alone: the worker may not have read it yet.
    dispatch.resend(st.sessions, st.valkey, st.keys, st.settings.worker_offline_seconds)
    assert job["id"] not in queue.queued(st.valkey, st.keys, worker)

    with st.sessions() as s:
        s.get(m.Job, uuid.UUID(job["id"])).assigned_at = datetime.now(UTC) - timedelta(
            seconds=dispatch.RESEND_SECONDS + 1
        )
        s.commit()
    dispatch.resend(st.sessions, st.valkey, st.keys, st.settings.worker_offline_seconds)  # or the dispatcher did
    assert job["id"] in queue.queued(st.valkey, st.keys, worker)
    on_queue = [i for i, fields in st.valkey.xrange(key) if fields[b"job_id"].decode() == job["id"]]
    assert len(on_queue) == 1
    assert dispatch.resend(st.sessions, st.valkey, st.keys, st.settings.worker_offline_seconds) == 0
