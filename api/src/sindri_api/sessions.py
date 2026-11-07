"""Browser sessions for Grafana (and later for users).

The UI calls the API with the admin token as a bearer token. Grafana runs
behind Sindri's nginx under /grafana/, and an embedded panel can't send that
header, so after signing in the UI also gets a session cookie. nginx asks the
API whether it's valid (GET /api/session/check, via auth_request) and passes
the user name to Grafana's auth proxy.

The cookie is stateless: "<expiry>.<user>.<signature>", HMAC-SHA256 with a key
derived from SINDRI_SECRET_KEY. Signing out deletes it in the browser; a stolen
cookie stays valid until it expires (SESSION_HOURS), or until the secret key
changes. That's acceptable while there's only the admin token; real users will
need server-side sessions.

The cookie only opens Grafana: the API's own endpoints still need the bearer
token, so the cookie can't be used for cross-site requests against the API.
"""

from __future__ import annotations

import hashlib
import hmac
import time

COOKIE = "sindri_session"
SESSION_HOURS = 12
# Grafana user for the admin token. Not "admin": that's Grafana's own admin.
ADMIN_USER = "sindri-admin"


def _key(secret_key: bytes) -> bytes:
    return hmac.new(secret_key, b"sindri session cookie v1", hashlib.sha256).digest()


def _sign(secret_key: bytes, payload: str) -> str:
    return hmac.new(_key(secret_key), payload.encode(), hashlib.sha256).hexdigest()


def issue(secret_key: bytes, user: str, now: float | None = None) -> str:
    expiry = int((now or time.time()) + SESSION_HOURS * 3600)
    payload = f"{expiry}.{user}"
    return f"{payload}.{_sign(secret_key, payload)}"


def verify(secret_key: bytes, cookie: str | None, now: float | None = None) -> str | None:
    """The cookie's user, or None if it's missing, forged or expired."""
    if not cookie or cookie.count(".") < 2:
        return None
    payload, signature = cookie.rsplit(".", 1)
    if not hmac.compare_digest(signature, _sign(secret_key, payload)):
        return None
    expiry, user = payload.split(".", 1)
    if not expiry.isdigit() or int(expiry) < (now or time.time()):
        return None
    return user
