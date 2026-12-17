# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Signing in through an OpenID Connect provider (oidc.py, docs: design/oidc.md), against a fake provider."""

from __future__ import annotations

import hmac
import time
import urllib.parse
import uuid

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from fake_oidc import CLIENT_ID, CLIENT_SECRET, FakeOidc, jwt
from glodrik_api import oidc, routes
from glodrik_api.settings import OidcSettings
from test_users import PASSWORD, make_user  # noqa: F401 - a fixture


@pytest.fixture(scope="module")
def fake():
    f = FakeOidc()
    yield f
    f.close()


@pytest.fixture
def sso(client, fake):
    """Turns single sign-on on for a test: sso(admin_groups={"x"}, ...) with other settings."""
    before = client.app.state.oidc

    def configure(**kw) -> oidc.Provider:
        cfg = OidcSettings(issuer=fake.base, client_id=CLIENT_ID, client_secret=CLIENT_SECRET, name="Keycloak", **kw)
        p = oidc.Provider(cfg, f"{client.app.state.settings.public_url}/api/oidc/callback")
        client.app.state.oidc = p
        return p

    configure()
    yield configure
    client.app.state.oidc = before
    client.cookies.clear()
    fake.id_token = fake.sign
    fake.userinfo = None
    fake.issuer_suffix = ""


def start(client, next: str = "/") -> dict:
    """GET /api/oidc/login: the authorization request's parameters."""
    r = client.get("/api/oidc/login", params={"next": next}, follow_redirects=False)
    assert r.status_code == 302, r.text
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r.headers["location"]).query))


def finish(client, fake, auth: dict, claims: dict | None = None, **params) -> urllib.parse.ParseResult:
    """The provider sends the browser back; where the API sends it on to."""
    code = uuid.uuid4().hex
    if claims is not None:
        fake.grant(code, auth["code_challenge"], claims)
    r = client.get(
        "/api/oidc/callback", params={"state": auth["state"], "code": code, **params}, follow_redirects=False
    )
    assert r.status_code == 302, r.text
    return urllib.parse.urlparse(r.headers["location"])


def query(url: urllib.parse.ParseResult) -> dict:
    return dict(urllib.parse.parse_qsl(url.query))


def sso_sign_in(client, fake, **claims) -> dict:
    """Signs in through the provider: the exchange's answer (token and user)."""
    auth = start(client)
    url = finish(client, fake, auth, fake.claims(auth["nonce"], **claims))
    assert url.path == "/login/sso", query(url).get("sso_error")
    r = client.post("/api/oidc/exchange", json={"code": query(url)["code"]})
    assert r.status_code == 200, r.text
    return r.json()


def new_name() -> str:
    return f"sso{uuid.uuid4().hex[:8]}"


def test_info(client, sso):
    assert client.get("/api/oidc").json() == {"enabled": True, "name": "Keycloak"}
    client.app.state.oidc = None
    assert client.get("/api/oidc").json() == {"enabled": False, "name": None}
    assert client.get("/api/oidc/login", follow_redirects=False).status_code == 404


def test_authorization_request(client, sso, fake):
    r = client.get("/api/oidc/login", params={"next": "/templates?x=1"}, follow_redirects=False)
    url = urllib.parse.urlparse(r.headers["location"])
    q = dict(urllib.parse.parse_qsl(url.query))
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{fake.base}/auth"
    assert q["response_type"] == "code" and q["client_id"] == CLIENT_ID and q["scope"] == "openid profile email"
    assert q["redirect_uri"] == f"{client.app.state.settings.public_url}/api/oidc/callback"
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) == 43 and q["state"] and q["nonce"]
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{routes.OIDC_COOKIE}=") and "HttpOnly" in cookie and "Path=/api/oidc" in cookie


def test_sign_in_creates_the_user(client, sso, fake, admin):
    name, sub = new_name(), str(uuid.uuid4())
    auth = start(client, "/templates/1")
    url = finish(
        client,
        fake,
        auth,
        fake.claims(
            auth["nonce"], sub=sub, preferred_username=name.upper(), name="Sam Sso", email=f"{name}@example.com"
        ),
    )
    public = urllib.parse.urlparse(client.app.state.settings.public_url)
    assert (url.scheme, url.netloc, url.path) == (public.scheme, public.netloc, "/login/sso")
    assert query(url)["next"] == "/templates/1" and "token" not in url.query
    r = client.post("/api/oidc/exchange", json={"code": query(url)["code"]})
    assert r.status_code == 200
    user = r.json()["user"]
    assert user["username"] == name and user["name"] == "Sam Sso" and user["email"] == f"{name}@example.com"
    assert user["sso"] and not user["is_admin"]
    me = client.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.status_code == 200 and me.json()["username"] == name
    # The code works once.
    assert client.post("/api/oidc/exchange", json={"code": query(url)["code"]}).status_code == 401
    # Audited: the session, via the provider.
    entries = client.get("/api/audit", params={"action": "session.created"}, headers=admin).json()["items"]
    assert any(e["object_name"] == name and e["changes"] == {"via": "oidc"} for e in entries)
    # A local password can't be set, nor signed in with.
    assert client.patch(f"/api/users/{user['id']}", json={"password": PASSWORD}, headers=admin).status_code == 422
    assert client.post("/api/session", json={"username": name, "password": PASSWORD}).status_code == 401


def test_next_sign_in_finds_the_user_by_subject(client, sso, fake):
    name, sub = new_name(), str(uuid.uuid4())
    first = sso_sign_in(client, fake, sub=sub, preferred_username=name, name="Old")
    # Renamed at the provider: still the same user, with the new display name and e-mail.
    again = sso_sign_in(client, fake, sub=sub, preferred_username=f"{name}x", name="New", email="new@example.com")
    assert again["user"]["id"] == first["user"]["id"] and again["user"]["username"] == name
    assert again["user"]["name"] == "New" and again["user"]["email"] == "new@example.com"


def test_userinfo_claims_are_added(client, sso, fake):
    name, sub = new_name(), str(uuid.uuid4())
    fake.userinfo = {"sub": sub, "email": f"{name}@example.com", "name": "From userinfo"}
    user = sso_sign_in(client, fake, sub=sub, preferred_username=name, name="From token")["user"]
    assert user["email"] == f"{name}@example.com" and user["name"] == "From token"  # the ID token's win
    fake.userinfo = {"sub": "someone else", "email": "other@example.com"}
    user = sso_sign_in(client, fake, sub=sub, preferred_username=name)["user"]
    assert user["email"] == f"{name}@example.com"  # another subject's userinfo is ignored


def failure(client, fake, auth: dict, claims: dict | None, **params) -> str:
    url = finish(client, fake, auth, claims, **params)
    assert url.path == "/login", url
    return query(url)["sso_error"]


@pytest.mark.parametrize(
    "change, why",
    [
        ({"iss": "https://evil.example.com"}, "another issuer"),
        ({"aud": "other-client"}, "another client"),
        ({"aud": ["other-client", CLIENT_ID], "azp": "other-client"}, "another client"),
        ({"exp": int(time.time()) - 3600}, "expired"),
        ({"iat": int(time.time()) + 3600}, "from the future"),
        ({"nonce": "replayed"}, "nonce"),
        ({"sub": ""}, "no subject"),
    ],
)
def test_bad_id_tokens(client, sso, fake, change, why):
    auth = start(client)
    claims = {**fake.claims(auth["nonce"], sub=str(uuid.uuid4()), preferred_username=new_name()), **change}
    assert why in failure(client, fake, auth, claims)


def test_issuer_with_a_trailing_slash(client, sso, fake):
    """authentik and Auth0 end their issuer in a slash, which the configured issuer loses when saved."""
    fake.issuer_suffix = "/"
    sso()
    assert sso_sign_in(client, fake, sub=str(uuid.uuid4()), preferred_username=new_name())["user"]["sso"]
    auth = start(client)
    claims = fake.claims(auth["nonce"], sub=str(uuid.uuid4()), preferred_username=new_name(), iss=fake.base)
    assert "another issuer" in failure(client, fake, auth, claims)


def test_issuer_must_match(client, sso, fake):
    fake.issuer_suffix = "/other"
    with pytest.raises(oidc.OidcError, match="calls itself"):
        sso().metadata()


def test_unsigned_and_wrongly_signed_tokens(client, sso, fake):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cases = {
        "none": lambda c: jwt({"alg": "none"}, c, lambda _: b""),
        "HS256": lambda c: jwt(
            {"alg": "HS256", "kid": fake.kid}, c, lambda d: hmac.digest(CLIENT_SECRET.encode(), d, "sha256")
        ),
        "other key": lambda c: jwt(
            {"alg": "RS256", "kid": fake.kid}, c, lambda d: other.sign(d, padding.PKCS1v15(), hashes.SHA256())
        ),
        "not a jwt": lambda c: "garbage",
    }
    for label, make in cases.items():
        fake.id_token = make
        auth = start(client)
        why = failure(
            client, fake, auth, fake.claims(auth["nonce"], sub=str(uuid.uuid4()), preferred_username=new_name())
        )
        assert "signature" in why or "signs ID tokens with" in why or "isn't a JWT" in why, (label, why)


def test_rotated_keys_are_fetched_again(client, sso, fake):
    sso_sign_in(client, fake, sub=str(uuid.uuid4()), preferred_username=new_name())  # keys cached
    fake.key, fake.kid = rsa.generate_private_key(public_exponent=65537, key_size=2048), "k2"
    sso_sign_in(client, fake, sub=str(uuid.uuid4()), preferred_username=new_name())


def test_state_is_used_once_and_bound_to_the_browser(client, sso, fake):
    auth = start(client)
    claims = fake.claims(auth["nonce"], sub=str(uuid.uuid4()), preferred_username=new_name())
    assert finish(client, fake, auth, claims).path == "/login/sso"
    assert "finished already" in failure(client, fake, auth, claims)  # the same state again
    assert "finished already" in failure(client, fake, {"state": "made-up", "code_challenge": ""}, None)
    # Started in one browser, finished in another (login CSRF): no cookie, or another one.
    auth = start(client)
    client.cookies.clear()
    assert "another browser" in failure(client, fake, auth, fake.claims(auth["nonce"], sub="x", preferred_username="x"))
    auth = start(client)
    client.cookies.clear()
    client.cookies.set(routes.OIDC_COOKIE, "someone-elses", path="/api/oidc")
    assert "another browser" in failure(client, fake, auth, None)


def test_provider_errors(client, sso, fake, admin):
    auth = start(client)
    why = failure(client, fake, auth, None, error="access_denied", error_description="User is not allowed")
    assert why == "the provider refused: User is not allowed"
    auth = start(client)
    assert "Code not valid" in failure(client, fake, auth, None)  # a code the provider doesn't know
    p = client.app.state.oidc
    client.app.state.oidc = oidc.Provider(
        OidcSettings(issuer=fake.base, client_id=CLIENT_ID, client_secret="wrong"), p.redirect_uri
    )
    auth = start(client)
    assert "Invalid client credentials" in failure(client, fake, auth, fake.claims(auth["nonce"], sub="x"))
    entries = client.get("/api/audit", params={"action": "session.failed"}, headers=admin).json()["items"]
    assert any(e["changes"].get("via") == "oidc" and "Invalid client" in e["changes"]["reason"] for e in entries)


def test_unreachable_provider(client, sso):
    client.app.state.oidc = oidc.Provider(
        OidcSettings(issuer="http://127.0.0.1:9", client_id="a", client_secret="b"), "http://x/api/oidc/callback"
    )
    r = client.get("/api/oidc/login", follow_redirects=False)
    assert (
        r.status_code == 302 and "can't be reached" in query(urllib.parse.urlparse(r.headers["location"]))["sso_error"]
    )


@pytest.mark.parametrize("raw", ["", "has space", "-dash", None])
def test_unusable_usernames(client, sso, fake, raw):
    auth = start(client)
    claims = fake.claims(
        auth["nonce"], sub=str(uuid.uuid4()), **({"preferred_username": raw} if raw is not None else {})
    )
    assert "isn't a usable Glodrik username" in failure(client, fake, auth, claims)


def test_existing_local_users(client, sso, fake, make_user, admin):  # noqa: F811
    local = make_user(new_name())
    auth = start(client)
    claims = fake.claims(auth["nonce"], sub=str(uuid.uuid4()), preferred_username=local["username"])
    assert "exists already" in failure(client, fake, auth, claims)
    # Allowed: linked, and its password is gone.
    sso(link_by_name=True)
    user = sso_sign_in(client, fake, sub=str(uuid.uuid4()), preferred_username=local["username"])["user"]
    assert user["id"] == local["id"] and user["sso"]
    assert client.post("/api/session", json={"username": local["username"], "password": PASSWORD}).status_code == 401
    # Linked to one subject only.
    auth = start(client)
    claims = fake.claims(auth["nonce"], sub=str(uuid.uuid4()), preferred_username=local["username"])
    assert "linked to another account" in failure(client, fake, auth, claims)
    # Never a system admin.
    auth = start(client)
    claims = fake.claims(auth["nonce"], sub=str(uuid.uuid4()), preferred_username="admin")
    assert "local system admin" in failure(client, fake, auth, claims)
    entries = client.get("/api/audit", params={"action": "user.linked"}, headers=admin).json()["items"]
    assert any(e["object_name"] == local["username"] for e in entries)


def test_disabled_users(client, sso, fake, admin):
    sub, name = str(uuid.uuid4()), new_name()
    user = sso_sign_in(client, fake, sub=sub, preferred_username=name)["user"]
    assert client.patch(f"/api/users/{user['id']}", json={"disabled": True}, headers=admin).status_code == 200
    auth = start(client)
    assert "disabled" in failure(client, fake, auth, fake.claims(auth["nonce"], sub=sub, preferred_username=name))


def test_admin_groups(client, sso, fake):
    sso(admin_groups=frozenset({"glodrik-admins"}))
    sub, name = str(uuid.uuid4()), new_name()
    assert sso_sign_in(client, fake, sub=sub, preferred_username=name, groups=["/glodrik-admins"])["user"]["is_admin"]
    assert not sso_sign_in(client, fake, sub=sub, preferred_username=name, groups=["ops"])["user"]["is_admin"]
    # Without admin groups, the admin right is Glodrik's own.
    sso()
    assert not sso_sign_in(client, fake, sub=sub, preferred_username=name, groups=["glodrik-admins"])["user"][
        "is_admin"
    ]


def test_directory_groups(client, sso, fake, admin, default_team):
    org = default_team["organization_id"]
    ops = client.post(
        "/api/groups",
        json={
            "organization_id": org,
            "name": f"Ops {uuid.uuid4().hex[:6]}",
            "directory_groups": ["linux-ops", "/unix/ops"],
        },
        headers=admin,
    ).json()
    dev = client.post(
        "/api/groups",
        json={"organization_id": org, "name": f"Dev {uuid.uuid4().hex[:6]}", "directory_groups": ["developers"]},
        headers=admin,
    ).json()
    assert ops["directory_groups"] == ["linux-ops", "/unix/ops"]
    sub, name = str(uuid.uuid4()), new_name()

    def members(group) -> dict:
        r = client.get(f"/api/groups/{group['id']}/members", headers=admin)
        return {x["username"]: x["source"] for x in r.json()}

    sso_sign_in(client, fake, sub=sub, preferred_username=name, groups=["/linux-ops", "other"])
    assert members(ops) == {name: "oidc"} and members(dev) == {}
    # Nested paths match, and a member added by hand stays when the provider's groups change.
    assert client.post(f"/api/groups/{dev['id']}/members", json={"username": name}, headers=admin).status_code == 201
    sso_sign_in(client, fake, sub=sub, preferred_username=name, groups=["unix/ops"])
    assert members(ops) == {name: "oidc"} and members(dev) == {name: "local"}
    sso_sign_in(client, fake, sub=sub, preferred_username=name, groups=[])
    assert members(ops) == {} and members(dev) == {name: "local"}
    # A groups claim as a nested claim or a single string.
    sso(groups_claim="realm_access.roles")
    sso_sign_in(client, fake, sub=sub, preferred_username=name, realm_access={"roles": ["linux-ops"]})
    assert members(ops) == {name: "oidc"}
    for g in (ops, dev):
        client.delete(f"/api/groups/{g['id']}", headers=admin)


def test_own_password_change_refused(client, sso, fake):
    out = sso_sign_in(client, fake, sub=str(uuid.uuid4()), preferred_username=new_name())
    r = client.put(
        "/api/me/password",
        json={"current_password": "", "new_password": PASSWORD},
        headers={"Authorization": f"Bearer {out['token']}"},
    )
    assert r.status_code == 422


def test_back_only_to_the_ui():
    for good in ("/", "/templates/1?tab=jobs"):
        assert routes._back(good) == good
    for bad in ("https://evil.example.com", "//evil.example.com", "/\\evil.example.com", "/api/session", "templates"):
        assert routes._back(bad) == "/"


def test_claim_helpers():
    assert oidc.claim_list({"groups": "ops"}, "groups") == ["ops"]
    assert oidc.claim_list({"a": {"b": ["x", 1]}}, "a.b") == ["x", "1"]
    assert oidc.claim_list({}, "groups") == []
    assert oidc.matches("ops", ["/ops"]) and oidc.matches("/ops", ["ops"]) and not oidc.matches("ops", ["/x/ops"])
    assert oidc.matches("/x/ops", ["/x/ops"])


def test_settings(monkeypatch):
    """Single sign-on from the environment (the settings page's are in test_settings.py)."""
    from glodrik_api.settings import SettingsError, env_values, oidc_settings

    for k in (
        "GLODRIK_OIDC_CLIENT_ID",
        "GLODRIK_OIDC_CLIENT_SECRET",
        "GLODRIK_OIDC_ADMIN_GROUPS",
        "GLODRIK_OIDC_NAME",
        "GLODRIK_OIDC_LINK_BY_NAME",
        "GLODRIK_OIDC_CA_FILE",
    ):
        monkeypatch.delenv(k, raising=False)  # the dev env sets some (its Keycloak)
    monkeypatch.setenv("GLODRIK_OIDC_ISSUER", "http://keycloak.example.com/realms/x")
    with pytest.raises(SettingsError, match="GLODRIK_OIDC_ISSUER: must be an https"):
        env_values()
    monkeypatch.setenv("GLODRIK_OIDC_ISSUER", "https://keycloak.example.com/realms/x/")
    with pytest.raises(SettingsError, match="public address"):
        oidc_settings(env_values(), None)
    with pytest.raises(SettingsError, match="client ID"):
        oidc_settings(env_values(), "https://glodrik.example.com")
    monkeypatch.setenv("GLODRIK_OIDC_CLIENT_ID", "glodrik")
    monkeypatch.setenv("GLODRIK_OIDC_CLIENT_SECRET", "s")
    monkeypatch.setenv("GLODRIK_OIDC_ADMIN_GROUPS", "a, b ,")
    cfg = oidc_settings(env_values(), "https://glodrik.example.com")
    assert cfg.issuer == "https://keycloak.example.com/realms/x" and cfg.admin_groups == {"a", "b"}
    assert not cfg.link_by_name and cfg.name == "Single sign-on"
