"""The session cookie that lets nginx open Grafana."""

from __future__ import annotations

import time

from sindri_api import sessions

KEY = b"k" * 32


def test_issue_and_verify():
    cookie = sessions.issue(KEY, "sindri-admin")
    assert sessions.verify(KEY, cookie) == "sindri-admin"
    assert sessions.verify(b"x" * 32, cookie) is None  # other secret key
    expiry, user, sig = cookie.split(".")
    assert sessions.verify(KEY, f"{expiry}.admin.{sig}") is None  # user changed
    assert sessions.verify(KEY, f"{int(expiry) + 999}.{user}.{sig}") is None  # expiry extended
    for bad in (None, "", "garbage", "1.2", "..."):
        assert sessions.verify(KEY, bad) is None


def test_expiry():
    old = sessions.issue(KEY, "sindri-admin", now=time.time() - sessions.SESSION_HOURS * 3600 - 1)
    assert sessions.verify(KEY, old) is None


def test_session_endpoints(client, admin, worker):
    client.cookies.clear()
    assert client.get("/api/session/check").status_code == 401
    assert client.post("/api/session").status_code == 401
    assert client.post("/api/session", headers=worker).status_code == 403

    r = client.post("/api/session", headers=admin)
    assert r.status_code == 204
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=strict" in set_cookie and "path=/" in set_cookie
    assert "secure" not in set_cookie  # plain http in tests
    check = client.get("/api/session/check")
    assert check.status_code == 204 and check.headers["x-sindri-user"] == "sindri-admin"

    # The cookie doesn't replace the bearer token on API endpoints.
    assert client.get("/api/jobs").status_code == 401

    assert client.delete("/api/session").status_code == 204
    assert client.get("/api/session/check").status_code == 401


def test_secure_cookie_behind_https(client, admin):
    r = client.post("/api/session", headers={**admin, "X-Forwarded-Proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()
    client.cookies.clear()
