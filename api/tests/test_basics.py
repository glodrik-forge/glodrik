# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"database": "ok", "valkey": "ok"}


def test_me_needs_a_session(client, admin, worker):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/me", headers=worker).status_code == 403
    me = client.get("/api/me", headers=admin).json()
    assert me["username"] == "admin" and me["is_admin"] is True


def test_settings_reject_weak_worker_token(monkeypatch, settings):
    import pytest

    from glodrik_api.settings import Settings, SettingsError

    monkeypatch.setenv("GLODRIK_WORKER_TOKEN", "short")
    with pytest.raises(SettingsError):
        Settings.from_env()
