def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"database": "ok", "valkey": "ok"}


def test_me_needs_admin_token(client, admin, worker):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer nope"}).status_code == 403
    assert client.get("/api/me", headers=worker).status_code == 403
    assert client.get("/api/me", headers=admin).json() == {"role": "admin"}


def test_settings_reject_weak_tokens(monkeypatch, settings):
    import pytest
    from sindri_api.settings import Settings, SettingsError
    monkeypatch.setenv("SINDRI_ADMIN_TOKEN", "short")
    with pytest.raises(SettingsError):
        Settings.from_env()
    monkeypatch.setenv("SINDRI_ADMIN_TOKEN", settings.worker_token)
    with pytest.raises(SettingsError, match="differ"):
        Settings.from_env()
