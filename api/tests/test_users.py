# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Users, sessions and who may do what (auth.py)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from conftest import sign_in
from glodrik_api import auth
from glodrik_api import models as m

PASSWORD = "correct horse battery"


@pytest.fixture
def make_user(client, admin):
    """Creates users through the API and deletes them afterwards."""
    made = []

    def make(username: str | None = None, **fields) -> dict:
        body = {"username": username or f"u{uuid.uuid4().hex[:8]}", "password": PASSWORD, **fields}
        r = client.post("/api/users", json=body, headers=admin)
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()

    yield make
    for id in made:
        client.delete(f"/api/users/{id}", headers=admin)


@pytest.fixture
def db(database_url):
    engine = create_engine(database_url)
    with Session(engine) as s:
        yield s
    engine.dispose()


# --- signing in -------------------------------------------------------------------


def test_sign_in(client, make_user):
    user = make_user("bob", name="Bob", email="bob@example.com")
    assert "password" not in user and "password_hash" not in user and user["last_login_at"] is None
    r = client.post("/api/session", json={"username": "  BOB ", "password": PASSWORD})  # case and spaces
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["username"] == "bob" and body["user"]["last_login_at"]
    assert "password_hash" not in body["user"]
    # The UI's session cookie: for every tab, unreadable by scripts, only for /api, not sent from other sites.
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("glodrik_session=") and "HttpOnly" in cookie and "Path=/api" in cookie
    assert "SameSite=strict" in cookie and "Secure" not in cookie  # plain HTTP here
    client.cookies.clear()
    me = client.get("/api/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.json()["name"] == "Bob"


def test_session_cookie(client, make_user):
    """The cookie signs the UI's requests in every tab; a change needs the UI's request header, which another site's
    page can't send; signing out ends the session and clears the cookie."""
    make_user("tabby")
    r = client.post("/api/session", json={"username": "tabby", "password": PASSWORD})
    assert client.get("/api/me").json()["username"] == "tabby"  # the cookie alone
    refused = client.post("/api/me/tokens", json={"name": "t"})
    assert refused.status_code == 403 and "X-Glodrik-Request" in refused.json()["detail"]
    assert client.delete("/api/session").status_code == 403  # signing out is a change, too
    assert client.get("/api/me").status_code == 200
    out = client.delete("/api/session", headers={"X-Glodrik-Request": "1"})
    assert out.status_code == 204 and 'glodrik_session=""' in out.headers["set-cookie"]
    client.cookies.set("glodrik_session", r.json()["token"], path="/api")
    assert client.get("/api/me").status_code == 401  # the session ended
    # Behind HTTPS (a proxy saying so) the cookie is Secure.
    https = client.post(
        "/api/session", json={"username": "tabby", "password": PASSWORD}, headers={"X-Forwarded-Proto": "https"}
    )
    assert "Secure" in https.headers["set-cookie"]


def test_wrong_password_and_unknown_user_look_the_same(client, make_user):
    make_user("carol")
    wrong = client.post("/api/session", json={"username": "carol", "password": "nope"})
    unknown = client.post("/api/session", json={"username": "nobody", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "wrong username or password"}


def test_tokens_are_stored_hashed(client, make_user, db):
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    token = headers["Authorization"].removeprefix("Bearer ")
    stored = db.scalars(select(m.UserSession.token_hash).where(m.UserSession.user_id == uuid.UUID(user["id"]))).all()
    assert stored == [auth.token_hash(token)] and token not in stored
    hashed = db.scalar(select(m.User.password_hash).where(m.User.id == uuid.UUID(user["id"])))
    assert hashed.startswith("$argon2id$") and PASSWORD not in hashed


def test_failed_sign_ins_are_throttled(client, make_user, valkey_client, settings):
    make_user("eve")
    make_user("frank")
    try:
        for _ in range(auth.MAX_FAILURES):
            assert client.post("/api/session", json={"username": "eve", "password": "guess"}).status_code == 401
        blocked = client.post("/api/session", json={"username": "eve", "password": PASSWORD})
        assert blocked.status_code == 429  # even with the right password
        assert 0 < int(blocked.headers["retry-after"]) <= auth.FAILURE_WINDOW
        other = client.post("/api/session", json={"username": "frank", "password": PASSWORD})
        assert other.status_code == 201  # per username
    finally:
        valkey_client.delete(f"{settings.valkey_prefix}:login-failures:eve")
    assert client.post("/api/session", json={"username": "eve", "password": PASSWORD}).status_code == 201


def test_success_resets_the_failure_count(client, make_user, valkey_client, settings):
    make_user("grace")
    for _ in range(auth.MAX_FAILURES - 1):
        client.post("/api/session", json={"username": "grace", "password": "guess"})
    sign_in(client, "grace", PASSWORD)
    assert valkey_client.get(f"{settings.valkey_prefix}:login-failures:grace") is None


# --- sessions ---------------------------------------------------------------------


def test_sign_out_ends_the_session(client, make_user):
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    assert client.delete("/api/session", headers=headers).status_code == 204
    assert client.get("/api/me", headers=headers).status_code == 401
    assert client.delete("/api/session").status_code == 204  # without a session too


def test_expired_sessions(client, make_user, db):
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    db.execute(
        update(m.UserSession)
        .where(m.UserSession.user_id == uuid.UUID(user["id"]))
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    db.commit()
    assert client.get("/api/me", headers=headers).status_code == 401
    assert auth.delete_expired_sessions(db) >= 1
    assert db.scalar(select(m.UserSession).where(m.UserSession.user_id == uuid.UUID(user["id"]))) is None


# --- what users without grants may do ------------------------------------------------

PUBLIC = {
    ("GET", "/api/health"),
    ("POST", "/api/session"),
    ("DELETE", "/api/session"),
    ("GET", "/api/me"),
    ("PUT", "/api/me/password"),
    ("GET", "/api/me/sign-ins"),  # the user's own (test_audit.py)
    # Signing in through the OIDC provider (test_oidc.py)
    ("GET", "/api/oidc"),
    ("GET", "/api/oidc/login"),
    ("GET", "/api/oidc/callback"),
    ("POST", "/api/oidc/exchange"),
    # External runs: a reporting token's, and the collection (test_external.py)
    ("POST", "/api/external/runs"),
    ("POST", "/api/external/runs/{id}/events"),
    ("POST", "/api/external/runs/{id}/finish"),
    ("GET", "/api/external/collection"),
    # The user's own API tokens, and the CLI's download (test_testruns.py)
    ("GET", "/api/me/tokens"),
    ("POST", "/api/me/tokens"),
    ("GET", "/api/cli/glodrik.pyz"),
    # Glodrik's version, the same for everyone signed in (test_settings.py)
    ("GET", "/api/about"),
    # What every signed-in browser saw (test_metrics_store.py)
    ("POST", "/api/browser"),
}


def test_users_without_grants_get_nothing(client, make_user, admin, default_team):
    """Every endpoint: lists are empty, everything else fails (404 for things, 403 for system admin
    things, 422 for bodies that don't even validate) - with real ids, so 404 means "not for you"."""
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    real = {"id": default_team["id"], "inv": default_team["id"]}
    checked = 0
    for template, methods in client.get("/api/openapi.json").json()["paths"].items():
        if template.startswith("/api/internal"):
            continue
        for method in methods:
            if (method.upper(), template) in PUBLIC:
                continue
            for ids in (real, None):
                path = re.sub(
                    r"\{(\w+)\}",
                    lambda x: str(uuid.uuid4()) if ids is None else ids.get(x[1], str(uuid.uuid4())),  # noqa: B023
                    template,
                )
                r = client.request(method.upper(), path, headers=headers, json={})
                if r.status_code == 200 and method == "get" and template == "/api/job-runs":
                    body = r.json()
                    assert body["total"] == 0 and body["items"] == body["templates"] == body["inventories"] == [], (
                        r.text
                    )
                elif r.status_code == 200 and method == "get" and template == "/api/job-runs/export":
                    assert len(r.text.strip().splitlines()) == 1, r.text  # the header only
                elif r.status_code == 200 and method == "get" and template == "/api/variables/reserved":
                    assert "ansible_user" in r.json()["names"], r.text  # Glodrik's fixed list, the same for everyone
                elif r.status_code == 200 and method == "get" and template == "/api/zones":
                    assert isinstance(r.json(), list), r.text  # for everyone signed in, with other tests' zones
                elif r.status_code == 200 and method == "get":
                    assert r.json() == [], (method, path, r.text)  # a list, and empty
                else:
                    assert r.status_code in (403, 404, 422), (method, path, r.status_code, r.text)
                checked += 1
    assert checked > 80
    me = client.get("/api/me", headers=headers)
    assert me.status_code == 200 and not me.json()["is_admin"]


def test_change_own_password(client, make_user):
    user = make_user("leonardo.long")
    current = sign_in(client, user["username"], PASSWORD)
    other = sign_in(client, user["username"], PASSWORD)
    url = "/api/me/password"
    assert (
        client.put(url, json={"current_password": "wrong", "new_password": "x" * 12}, headers=current).status_code
        == 422
    )
    assert (
        client.put(url, json={"current_password": PASSWORD, "new_password": "short"}, headers=current).status_code
        == 422
    )
    assert (
        client.put(
            url, json={"current_password": PASSWORD, "new_password": "LEONARDO.LONG"}, headers=current
        ).status_code
        == 422
    )
    assert (
        client.put(
            url, json={"current_password": PASSWORD, "new_password": "a new password!"}, headers=current
        ).status_code
        == 204
    )
    assert client.get("/api/me", headers=current).status_code == 200  # this session stays
    assert client.get("/api/me", headers=other).status_code == 401  # others end
    sign_in(client, user["username"], "a new password!")


# --- managing users -----------------------------------------------------------------


def test_create_and_list(client, admin, make_user):
    user = make_user("Heidi.Admin", is_admin=True)
    assert user["username"] == "heidi.admin" and user["is_admin"] and not user["disabled"]
    listed = client.get("/api/users", headers=admin).json()
    assert "heidi.admin" in [u["username"] for u in listed]
    assert all("password_hash" not in u for u in listed)
    r = client.post("/api/users", json={"username": "HEIDI.admin", "password": PASSWORD}, headers=admin)
    assert r.status_code == 409 and r.json()["detail"] == "username already exists"


@pytest.mark.parametrize(
    "body",
    [
        {"username": "a b", "password": PASSWORD},  # see schemas.USERNAME_RE (e-mail addresses are fine)
        {"username": "a!b", "password": PASSWORD},
        {"username": "-x", "password": PASSWORD},
        {"username": "", "password": PASSWORD},
        {"username": "ok", "password": "too short"},
        {"username": "longpassword", "password": "LongPassword"},  # the username
        {"username": "ok", "password": PASSWORD, "email": "not-an-email"},
        {"username": "ok", "password": PASSWORD, "password_hash": "x"},
    ],
)
def test_create_rejects(client, admin, body):
    assert client.post("/api/users", json=body, headers=admin).status_code == 422


def test_update(client, admin, make_user):
    user = make_user()
    url = f"/api/users/{user['id']}"
    r = client.patch(url, json={"name": "Ivan", "email": "ivan@example.com", "is_admin": True}, headers=admin)
    assert r.status_code == 200 and r.json()["name"] == "Ivan" and r.json()["is_admin"]
    assert client.patch(url, json={"is_admin": None}, headers=admin).status_code == 422
    assert client.patch(url, json={"username": "renamed"}, headers=admin).status_code == 422


def test_password_reset_ends_sessions(client, admin, make_user):
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    assert (
        client.patch(f"/api/users/{user['id']}", json={"password": "reset by admin"}, headers=admin).status_code == 200
    )
    assert client.get("/api/me", headers=headers).status_code == 401
    sign_in(client, user["username"], "reset by admin")


def test_disabled_users_are_signed_out(client, admin, make_user):
    user = make_user(is_admin=True)
    headers = sign_in(client, user["username"], PASSWORD)
    url = f"/api/users/{user['id']}"
    assert client.patch(url, json={"disabled": True}, headers=admin).json()["disabled"]
    assert client.get("/api/me", headers=headers).status_code == 401
    r = client.post("/api/session", json={"username": user["username"], "password": PASSWORD})
    assert r.status_code == 401 and r.json()["detail"] == "wrong username or password"
    client.patch(url, json={"disabled": False}, headers=admin)
    sign_in(client, user["username"], PASSWORD)


def test_deleted_users_are_signed_out(client, admin, make_user):
    user = make_user(is_admin=True)
    headers = sign_in(client, user["username"], PASSWORD)
    assert client.delete(f"/api/users/{user['id']}", headers=admin).status_code == 204
    assert client.get("/api/me", headers=headers).status_code == 401
    assert client.get(f"/api/users/{user['id']}", headers=admin).status_code == 404


def test_admins_cant_lock_themselves_out(client, admin, admin_user):
    url = f"/api/users/{admin_user['id']}"
    for body in ({"is_admin": False}, {"disabled": True}):
        r = client.patch(url, json=body, headers=admin)
        assert r.status_code == 409 and "yourself" in r.json()["detail"]
    assert client.delete(url, headers=admin).status_code == 409
    assert client.patch(url, json={"is_admin": True, "disabled": False}, headers=admin).status_code == 200


def test_another_admin_can_demote(client, make_user):
    other = make_user(is_admin=True)
    headers = sign_in(client, other["username"], PASSWORD)
    target = make_user(is_admin=True)
    r = client.patch(f"/api/users/{target['id']}", json={"is_admin": False}, headers=headers)
    assert r.status_code == 200 and not r.json()["is_admin"]


# --- ensure-admin -------------------------------------------------------------------


def test_ensure_admin(client, admin, monkeypatch, capsys):
    from glodrik_api.__main__ import ensure_admin

    monkeypatch.setenv("GLODRIK_ADMIN_PASSWORD", "first admin pass")
    ensure_admin("Judy")
    assert "created admin judy" in capsys.readouterr().out
    headers = sign_in(client, "judy", "first admin pass")
    judy = client.get("/api/me", headers=headers).json()
    assert judy["is_admin"]
    ensure_admin("judy")  # unchanged: the session stays
    assert "already set up" in capsys.readouterr().out
    assert client.get("/api/me", headers=headers).status_code == 200

    client.patch(f"/api/users/{judy['id']}", json={"is_admin": False, "disabled": True}, headers=admin)
    monkeypatch.setenv("GLODRIK_ADMIN_PASSWORD", "second admin pass")
    ensure_admin("judy")
    assert "updated admin judy" in capsys.readouterr().out
    assert client.get("/api/me", headers=headers).status_code == 401
    me = client.get("/api/me", headers=sign_in(client, "judy", "second admin pass")).json()
    assert me["is_admin"] and not me["disabled"]
    client.delete(f"/api/users/{judy['id']}", headers=admin)

    monkeypatch.setenv("GLODRIK_ADMIN_PASSWORD", "short")
    with pytest.raises(SystemExit):
        ensure_admin("kim")
