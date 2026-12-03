# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Users, passwords and sessions.

Users are internal: a username and an Argon2id password hash. Signing in
(POST /api/session) creates a session with a random token, which the client
sends as a bearer token. The database only holds the token's SHA-256 hash, so
a copy of the database can't be used to sign in.

The UI gets the token as a cookie as well (SESSION_COOKIE: HttpOnly, so no
script can read it; SameSite=Strict and only for /api), so every tab of the
browser shares the session. A cookie-signed request that changes something must
also carry CSRF_HEADER, which another site's page can't send. The CLI and API
tokens use the Authorization header, which needs neither.

Sessions end after SESSION_HOURS, when signing out, and for all of a user's
sessions when the user is disabled or deleted or their password changes.

Failed sign-ins are counted per username in Valkey: after MAX_FAILURES within
FAILURE_WINDOW seconds, signing in as that user is refused until the window
has passed, even with the right password. That slows down guessing, and also
lets anyone block a known username for that long.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import valkey
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import models as m
from .queue import Keys

SESSION_HOURS = 12
SESSION_COOKIE = "glodrik_session"
CSRF_HEADER = "X-Glodrik-Request"
MAX_FAILURES = 10
FAILURE_WINDOW = 15 * 60

_hasher = PasswordHasher()  # Argon2id, RFC 9106 low-memory profile (64 MiB, 3 passes)
_dummy_hash: str | None = None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def check_password(user: m.User | None, password: str) -> bool:
    """True if the password is the user's. Takes as long for unknown users, so timing doesn't reveal usernames."""
    global _dummy_hash
    if user is None:
        _dummy_hash = _dummy_hash or _hasher.hash(secrets.token_urlsafe(16))
        try:
            _hasher.verify(_dummy_hash, password)
        except VerificationError:
            pass
        return False
    try:
        _hasher.verify(user.password_hash, password)
    except VerificationError, InvalidHashError:
        return False
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = _hasher.hash(password)
    return True


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: m.User) -> str:
    """Returns the new session's token; the caller commits."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    db.add(
        m.UserSession(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=token_hash(token),
            expires_at=now + timedelta(hours=SESSION_HOURS),
        )
    )
    user.last_login_at = now
    return token


def set_session_cookie(response, request, token: str) -> None:
    """The session for every tab: HttpOnly, SameSite=Strict, only sent to /api; Secure over HTTPS (also behind a
    proxy that says so)."""
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_HOURS * 3600, path="/api", httponly=True, samesite="strict", secure=https
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/api", httponly=True, samesite="strict")


def find_session(db: Session, token: str | None) -> m.UserSession | None:
    """The token's session if it's valid: not expired, and its user not disabled."""
    if not token:
        return None
    found = db.scalar(select(m.UserSession).where(m.UserSession.token_hash == token_hash(token)))
    if found is None or found.expires_at <= datetime.now(UTC) or found.user.disabled:
        return None
    return found


API_TOKEN_PREFIX = "glodrik_pat_"  # noqa: S105
API_TOKEN_USED_EVERY = timedelta(minutes=1)  # last_used_at is written at most this often


@dataclass
class TokenSession:
    """A request signed with a personal API token: what endpoints use of a session (the user; no session id)."""

    user: m.User
    token: m.ApiToken
    id: uuid.UUID | None = None


def new_api_token() -> str:
    return API_TOKEN_PREFIX + secrets.token_urlsafe(32)


def find_api_token(db: Session, token: str | None) -> TokenSession | None:
    """The personal API token's user if it's valid: not expired, the user not disabled."""
    if not token or not token.startswith(API_TOKEN_PREFIX):
        return None
    found = db.scalar(select(m.ApiToken).where(m.ApiToken.token_hash == token_hash(token)))
    now = datetime.now(UTC)
    if found is None or (found.expires_at is not None and found.expires_at <= now) or found.user.disabled:
        return None
    if found.last_used_at is None or found.last_used_at < now - API_TOKEN_USED_EVERY:
        found.last_used_at = now
        db.commit()
    return TokenSession(user=found.user, token=found)


def end_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(m.UserSession).where(m.UserSession.token_hash == token_hash(token)))


def end_user_sessions(db: Session, user_id: uuid.UUID, keep: uuid.UUID | None = None) -> None:
    query = delete(m.UserSession).where(m.UserSession.user_id == user_id)
    if keep is not None:
        query = query.where(m.UserSession.id != keep)
    db.execute(query)


def delete_expired_sessions(db: Session) -> int:
    result: Any = db.execute(delete(m.UserSession).where(m.UserSession.expires_at <= datetime.now(UTC)))
    db.commit()
    return result.rowcount


class Throttle:
    """Failed sign-ins per username, see the module docstring."""

    def __init__(self, v: valkey.Valkey, keys: Keys) -> None:
        self.v, self.keys = v, keys

    def blocked_for(self, username: str) -> int:
        """Seconds until signing in as this user is allowed again; 0 if it is."""
        key = self.keys.login_failures(username)
        if int(self.v.get(key) or 0) < MAX_FAILURES:
            return 0
        return max(int(self.v.ttl(key)), 1)

    def failed(self, username: str) -> None:
        key = self.keys.login_failures(username)
        with self.v.pipeline() as p:
            p.incr(key)
            p.expire(key, FAILURE_WINDOW, nx=True)
            p.execute()

    def succeeded(self, username: str) -> None:
        self.v.delete(self.keys.login_failures(username))
