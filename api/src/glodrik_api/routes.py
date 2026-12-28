# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""API routes. /api/health and signing in need nothing; everything else a session, and each route checks
the user's capabilities (access.py); /api/internal needs the worker token."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import logging
import re
import secrets
import time
import uuid
from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, NoReturn, TypeVar, overload
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy import ColumnElement, and_, case, false, func, or_, select, true, update
from sqlalchemy import delete as sa_delete
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import object_session, selectinload

from . import (
    audit,
    auth,
    certs,
    commands,
    commit_status,
    compare,
    crypto,
    dates,
    dispatch,
    environments,
    facts,
    frontends,
    gateway_checks,
    host_requests,
    inventories,
    jobspec,
    library_jobs,
    lifecycle,
    mail,
    metrics_store,
    notifications,
    oidc,
    project_archives,
    recurrence,
    retention,
    slack,
    source_types,
    summaries,
    teams,
    telemetry,
    topology,
    updates,
    versions,
    webhooks,
)
from . import models as m
from . import schemas as s
from . import survey as survey_mod
from .access import ADMIN, EDIT, OWNED_KINDS, REMOVABLE, REMOVAL, RUN, TEST, USE, VIEW, Access, TeamAccess, need
from .access import ALL as ALL_CAPS
from .app import AccessDep, AdminUser, CurrentSession, SessionDep, SignedIn, Worker, health, request_info

router = APIRouter(prefix="/api")
admin = APIRouter(dependencies=[SignedIn])  # any signed-in user; each route checks capabilities
internal = APIRouter(prefix="/internal", dependencies=[Worker])

log = logging.getLogger(__name__)
T = TypeVar("T", bound=m.Base)


# --- helpers -------------------------------------------------------------------


def get_or_404(session, model: type[T], id: uuid.UUID) -> T:
    obj = session.get(model, id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__tablename__[:-1]} not found")
    return obj


@overload
def ref(session, model: type[T], id: uuid.UUID, field: str) -> T: ...
@overload
def ref(session, model: type[T], id: uuid.UUID | None, field: str) -> T | None: ...
def ref(session, model: type[T], id: uuid.UUID | None, field: str) -> T | None:
    if id is None:
        return None
    obj = session.get(model, id)
    if obj is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: not found")
    return obj


def commit(session, conflict: str = "conflicts with existing data", unique: str = "name already exists") -> None:
    try:
        session.commit()
    except IntegrityError as e:
        session.rollback()
        msg = str(e.orig).lower()
        if "unique" in msg or "duplicate" in msg:
            detail = unique
        elif "foreign key" in msg:
            detail = "still in use"
        else:
            detail = conflict
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from None


def delete(session, obj, in_use: str = "still in use") -> Response:
    session.delete(obj)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, in_use) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def contains(text: str) -> str:
    """A LIKE pattern matching text anywhere, with LIKE's wildcards taken literally (escape "\\")."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def apply(obj, patch: s.Patch, skip: tuple[str, ...] = ()) -> None:
    for field in patch.model_fields_set - set(skip):
        setattr(obj, field, getattr(patch, field))


# --- health --------------------------------------------------------------------


@router.get("/health")
def get_health(request: Request, response: Response) -> dict:
    """No authentication: for load balancers and the dev script."""
    result = health(request)
    if any(v != "ok" for v in result.values()):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@admin.get("/about")
def about(session: SessionDep) -> dict:
    """Glodrik's version, as this API instance runs it, for the About page (every signed-in user; the other
    components' versions are the topology's, for system admins), and the level: the oldest release among the hosts,
    whose features every host has (versions.py)."""
    return {"version": topology.version(), "level": versions.text(versions.level(session))}


# --- sessions and users (auth.py) --------------------------------------------------


# --- signing in through OpenID Connect (oidc.py) ------------------------------------------
# The provider's users are created at their first sign-in (or linked to a local user of
# the same name, if GLODRIK_OIDC_LINK_BY_NAME allows it and it isn't a system admin), and their name, e-mail,
# admin right (GLODRIK_OIDC_ADMIN_GROUPS) and directory group memberships are updated at every sign-in.

OIDC_COOKIE = "glodrik_oidc"


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _back(path: str) -> str:
    """Where the provider may send users back to after signing in: a page of the UI, never elsewhere."""
    return path if path.startswith("/") and not path.startswith(("//", "/\\", "/api")) else "/"


@router.get("/oidc", response_model=s.OidcInfo)
def oidc_info(request: Request):
    """No authentication: the login page asks whether to offer signing in through the provider."""
    p = request.app.state.oidc
    return {"enabled": p is not None, "name": p.settings.name if p else None}


def _oidc_failed(request: Request, session, reason: str, name: str = "oidc") -> RedirectResponse:
    audit.record(
        session,
        "session.failed",
        "user",
        None,
        name[:63],
        {"reason": reason, "via": "oidc"},
        actor={"type": "anonymous", "id": None, "name": name[:63]},
    )
    session.commit()
    out = RedirectResponse(f"{request.app.state.settings.public_url}/login?{urlencode({'sso_error': reason})}", 302)
    out.delete_cookie(OIDC_COOKIE, path="/api/oidc")
    return out


@router.get("/oidc/login")
def oidc_login(request: Request, session: SessionDep, next: str = "/"):
    """Starts signing in: on to the provider, with a state, a nonce and PKCE, bound to this browser."""
    p = request.app.state.oidc
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "single sign-on isn't set up")
    state, nonce, binding = secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier, challenge = oidc.pkce()
    try:
        url = p.authorize_url(state, nonce, challenge)
    except oidc.OidcError as e:
        return _oidc_failed(request, session, str(e))
    request.app.state.valkey.set(
        request.app.state.keys.oidc_state(state),
        json.dumps({"nonce": nonce, "verifier": verifier, "binding": _sha(binding), "next": _back(next)}),
        ex=oidc.STATE_SECONDS,
    )
    out = RedirectResponse(url, 302)
    out.set_cookie(
        OIDC_COOKIE,
        binding,
        max_age=oidc.STATE_SECONDS,
        path="/api/oidc",
        httponly=True,
        samesite="lax",
        secure=request.app.state.settings.public_url.startswith("https://"),
    )
    return out


def _oidc_user(session, cfg, claims: dict) -> m.User:
    """The user the provider signed in: found by issuer and subject, else created, or linked by name if allowed;
    their name, e-mail, admin right and directory groups updated."""
    sub = str(claims["sub"])
    ident = session.scalar(
        select(m.UserIdentity).where(m.UserIdentity.issuer == cfg.issuer, m.UserIdentity.subject == sub)
    )
    groups = oidc.claim_list(claims, cfg.groups_claim)
    if ident is not None:
        user = session.get(m.User, ident.user_id)
    else:
        raw = claims.get(cfg.username_claim)
        username = str(raw or "").strip().lower()
        if not re.match(s.USERNAME_RE, username):
            raise oidc.OidcError(
                f"the provider's {cfg.username_claim} ({raw!r}) isn't a usable Glodrik username "
                "(letters, digits, '.', '_', '-' and '@', up to 63)"
            )
        user = session.scalar(select(m.User).where(m.User.username == username))
        if user is not None:
            if user.identities:
                raise oidc.OidcError(f"{username} is linked to another account of the provider")
            if user.is_admin:
                raise oidc.OidcError(f"{username} is a local system admin, and those are never linked to the provider")
            if not cfg.link_by_name:
                raise oidc.OidcError(
                    f"a Glodrik user {username} exists already; an admin can rename it, or allow "
                    "linking by name (GLODRIK_OIDC_LINK_BY_NAME)"
                )
            audit.record(session, "user.linked", "user", user.id, user.username, {"issuer": cfg.issuer, "subject": sub})
            user.password_hash = ""  # from now on only through the provider (it may disable the account there)
        else:
            user = m.User(id=uuid.uuid4(), username=username, password_hash="", name="", email="")
            session.add(user)
            session.flush()
        ident = m.UserIdentity(id=uuid.uuid4(), user_id=user.id, issuer=cfg.issuer, subject=sub)
        session.add(ident)
    if user.disabled:
        raise oidc.OidcError(f"{user.username} is disabled in Glodrik")
    ident.last_login_at = datetime.now(UTC)
    name = claims.get("name") or " ".join(x for x in (claims.get("given_name"), claims.get("family_name")) if x)
    if isinstance(name, str) and name and user.name != name[:127]:
        user.name = name[:127]
    email = claims.get("email")
    if (
        isinstance(email, str)
        and len(email) <= 254
        and claims.get("email_verified", True) is not False
        and user.email != email
    ):
        user.email = email
    if cfg.admin_groups:
        admin = any(oidc.matches(g, groups) for g in cfg.admin_groups)
        if user.is_admin != admin:
            user.is_admin = admin
    # Directory groups: memberships from the provider follow its groups; ones added by hand stay.
    G = m.user_group_members.c
    have = dict(session.execute(select(G.user_group_id, G.source).where(G.user_id == user.id)).all())
    for g in session.scalars(select(m.UserGroup)):
        if not g.directory_groups:
            continue
        want = any(oidc.matches(d, groups) for d in g.directory_groups)
        if want and g.id not in have:
            session.execute(m.user_group_members.insert().values(user_group_id=g.id, user_id=user.id, source="oidc"))
            audit.record(
                session,
                "user_group.member_added",
                "user_group",
                g.id,
                g.name,
                {"user": user.username, "source": "oidc"},
                organization_id=g.organization_id,
            )
        elif not want and have.get(g.id) == "oidc":
            session.execute(m.user_group_members.delete().where(G.user_group_id == g.id, G.user_id == user.id))
            audit.record(
                session,
                "user_group.member_removed",
                "user_group",
                g.id,
                g.name,
                {"user": user.username, "source": "oidc"},
                organization_id=g.organization_id,
            )
    return user


@router.get("/oidc/callback")
def oidc_callback(
    request: Request, session: SessionDep, state: str = "", code: str = "", error: str = "", error_description: str = ""
):
    """The provider sends the browser back here: the sign-in is checked and finished, and the browser goes on to
    the UI with a one-time code for the session."""
    p = request.app.state.oidc
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "single sign-on isn't set up")
    v, keys = request.app.state.valkey, request.app.state.keys
    raw = v.getdel(keys.oidc_state(state)) if state else None
    if raw is None:
        return _oidc_failed(request, session, "the sign-in took too long or was finished already; please try again")
    started = json.loads(raw)
    if not secrets.compare_digest(_sha(request.cookies.get(OIDC_COOKIE, "")), started["binding"]):
        return _oidc_failed(request, session, "the sign-in was started in another browser; please try again")
    if error:
        return _oidc_failed(request, session, f"the provider refused: {(error_description or error)[:200]}")
    session.info["actor"] = audit.system("sign-in (oidc)")
    try:
        claims = p.sign_in(code, started["verifier"], started["nonce"])
        user = _oidc_user(session, p.settings, claims)
    except oidc.OidcError as e:
        session.rollback()
        return _oidc_failed(request, session, str(e))
    token = auth.create_session(session, user)
    session.info["actor"] = audit.user(user)
    audit.record(session, "session.created", "user", user.id, user.username, {"via": "oidc"})
    session.commit()
    one = secrets.token_urlsafe(32)
    v.set(keys.oidc_code(_sha(one)), token, ex=oidc.CODE_SECONDS)
    out = RedirectResponse(
        f"{request.app.state.settings.public_url}/login/sso?{urlencode({'code': one, 'next': started['next']})}", 302
    )
    out.delete_cookie(OIDC_COOKIE, path="/api/oidc")
    return out


@router.post("/oidc/exchange", response_model=s.LoginOut)
def oidc_exchange(body: s.OidcExchange, request: Request, response: Response, session: SessionDep):
    """The UI's one-time code (a minute, once) for the session's token, also set as the session cookie."""
    token = request.app.state.valkey.getdel(request.app.state.keys.oidc_code(_sha(body.code)))
    found = auth.find_session(session, token.decode()) if token else None
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "the sign-in code is unknown or used; please sign in again")
    auth.set_session_cookie(response, request, token.decode())
    return {"token": token.decode(), "user": found.user}


def _token(authorization: str | None) -> str | None:
    return authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else None


@router.post("/session", response_model=s.LoginOut, status_code=201)
def sign_in(body: s.LoginIn, session: SessionDep, request: Request, response: Response):
    """Signs in: returns a session token for the Authorization header, and sets it as the UI's session cookie."""
    throttle = auth.Throttle(request.app.state.valkey, request.app.state.keys)
    user = session.scalar(select(m.User).where(m.User.username == body.username))

    def failed(reason: str) -> None:
        # Recorded on its own: nothing else is committed. The name as typed, cut short (it may be a password).
        audit.record(
            session,
            "session.failed",
            "user",
            user.id if user else None,
            body.username[:63],
            {"reason": reason},
            actor={"type": "anonymous", "id": None, "name": body.username[:63]},
        )
        session.commit()

    if wait := throttle.blocked_for(body.username):
        failed("too many failed sign-ins")
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many failed sign-ins, try again later",
            headers={"Retry-After": str(wait)},
        )
    right = auth.check_password(user, body.password)
    if user is None or not right or user.disabled:
        throttle.failed(body.username)
        failed("user disabled" if right else "wrong username or password")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong username or password")
    throttle.succeeded(body.username)
    token = auth.create_session(session, user)
    session.info["actor"] = audit.user(user)
    audit.record(session, "session.created", "user", user.id, user.username)
    session.commit()
    auth.set_session_cookie(response, request, token)
    return {"token": token, "user": user}


@router.delete("/session", status_code=204)
def sign_out(session: SessionDep, request: Request, authorization: Annotated[str | None, Header()] = None) -> Response:
    """Ends the session of the bearer token or the session cookie, and clears the cookie. Needs neither: without a
    valid one, nothing happens."""
    token = _token(authorization)
    if (
        token is None
        and (token := request.cookies.get(auth.SESSION_COOKIE))
        and not request.headers.get(auth.CSRF_HEADER)
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"missing the {auth.CSRF_HEADER} header")
    if (found := auth.find_session(session, token)) is not None:
        audit.record(session, "session.ended", "user", found.user.id, found.user.username, actor=audit.user(found.user))
    auth.end_session(session, token)
    session.commit()
    out = Response(status_code=status.HTTP_204_NO_CONTENT)
    auth.clear_session_cookie(out)
    return out


@router.get("/me", response_model=s.MeOut)
def me(found: CurrentSession):
    """The signed-in user. Works for every user, admin or not."""
    return {**s.UserOut.model_validate(found.user).model_dump(), "date_format": dates.FORMAT}


@router.get("/me/sign-ins", response_model=s.AuditOut)
def my_sign_ins(found: CurrentSession, session: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    """The user's own sign-ins, failed ones and sign-outs, newest first: to notice one that wasn't them."""
    A = m.AuditEntry
    cond = and_(A.object_type == "user", A.object_id == str(found.user.id), A.action.startswith("session."))
    total = session.scalar(select(func.count()).select_from(A).where(cond))
    items = session.scalars(select(A).where(cond).order_by(A.id.desc()).limit(limit)).all()
    return {"total": total, "items": items, "object_types": []}


@router.put("/me/password", status_code=204)
def change_own_password(body: s.PasswordChange, found: CurrentSession, session: SessionDep) -> Response:
    """Ends the user's other sessions; this one stays."""
    user = found.user
    if not auth.check_password(user, body.current_password):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "current_password: wrong password")
    _set_password(session, user, body.new_password, keep=found.id)
    commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _set_password(session, user: m.User, password: str, keep: uuid.UUID | None = None) -> None:
    if user.sso:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "password: the user signs in through the single sign-on provider, without one",
        )
    if password.lower() == user.username:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "password: must not be the username")
    user.password_hash = auth.hash_password(password)
    auth.end_user_sessions(session, user.id, keep=keep)


def _not_yourself(current: m.User, user: m.User, what: str) -> None:
    """Admins can't lock themselves out; another admin has to do it."""
    if user.id == current.id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"you can't {what} yourself")


@admin.get("/users", response_model=list[s.UserOut])
def list_users(session: SessionDep, _: AdminUser):
    """With the organizations each is a member of (_member_ids)."""
    orgs: dict[uuid.UUID, set[str]] = {}
    for org in session.scalars(select(m.Organization)):
        for uid in session.scalars(_member_ids(org.id)):
            orgs.setdefault(uid, set()).add(org.name)
    return [
        s.UserOut.model_validate(u).model_copy(update={"organizations": sorted(orgs.get(u.id, ()))})
        for u in session.scalars(select(m.User).order_by(m.User.username))
    ]


@admin.post("/users", response_model=s.UserOut, status_code=201)
def create_user(body: s.UserIn, session: SessionDep, _: AdminUser):
    user = m.User(id=uuid.uuid4(), **body.model_dump(exclude={"password"}), password_hash="")
    _set_password(session, user, body.password)
    session.add(user)
    commit(session, unique="username already exists")
    return user


@admin.get("/users/{id}", response_model=s.UserOut)
def get_user(id: uuid.UUID, session: SessionDep, _: AdminUser):
    return get_or_404(session, m.User, id)


@admin.patch("/users/{id}", response_model=s.UserOut)
def update_user(id: uuid.UUID, body: s.UserPatch, session: SessionDep, current: AdminUser):
    user = get_or_404(session, m.User, id)
    fields = body.model_fields_set
    if None in (getattr(body, f) for f in fields):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "fields can't be null")
    if body.is_admin is False:
        _not_yourself(current, user, "remove admin from")
    if body.disabled:
        _not_yourself(current, user, "disable")
        auth.end_user_sessions(session, user.id)
    if body.password is not None:
        _set_password(session, user, body.password)
    apply(user, body, skip=("password",))
    commit(session)
    return user


@admin.delete("/users/{id}", status_code=204)
def delete_user(id: uuid.UUID, session: SessionDep, current: AdminUser):
    user = get_or_404(session, m.User, id)
    _not_yourself(current, user, "delete")
    return delete(session, user)  # sessions go with it (CASCADE); jobs keep the username


# --- organizations, teams and owners ------------------------------------------------


def with_access(obj, caps):
    """Sets what the user may do with obj, for its response (schemas.Access). The built-in project can't be changed
    (commands.py)."""
    if isinstance(obj, m.Project) and obj.kind == "built_in":
        caps = set(caps) - {EDIT}
    obj.access = sorted(caps)
    return obj


def _need_org(acc, org_id: uuid.UUID, cap: str) -> None:
    """Members see their organizations even without a grant on the organization itself."""
    if not acc.sees_org(org_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "organization not found")
    if cap != VIEW and cap not in acc.org(org_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"not allowed: needs {cap} on the organization")


def _need_team(acc, team_id: uuid.UUID, cap: str) -> None:
    """Teams show for whoever can see anything in them; cap is checked on the team itself."""
    if not acc.sees_team(team_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "team not found")
    if cap != VIEW and cap not in acc.team(team_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"not allowed: needs {cap} on the team")


def _org_out(acc, orgs: list[m.Organization]) -> list[m.Organization]:
    for o in orgs:
        with_access(o, acc.org(o.id))
    return orgs


@admin.get("/organizations", response_model=list[s.OrganizationOut])
def list_organizations(session: SessionDep, acc: AccessDep):
    """The organizations the user is a member of; all for system admins."""
    orgs = session.scalars(select(m.Organization).order_by(m.Organization.name))
    return _org_out(acc, [o for o in orgs if acc.sees_org(o.id)])


# --- workers and topology --------------------------------------


METRIC_PERIODS = {
    "1h": timedelta(hours=1),
    "24h": timedelta(days=1),
    "7d": timedelta(days=7),
    "90d": timedelta(days=90),
}


@admin.get("/metrics/series")
def metric_series(
    request: Request, _: AdminUser, component: Annotated[str | None, Query(max_length=63)] = None
) -> list[dict]:
    """The metrics store's series (metrics_store.py): component, instance, name, labels, unit, last seen."""
    return metrics_store.Store(request.app.state.metrics_engine).list_series(component)


@admin.get("/metrics")
def metric_points(
    request: Request,
    _: AdminUser,
    component: Annotated[str, Query(max_length=63)],
    name: Annotated[list[str], Query(max_length=30)],
    instance: Annotated[str | None, Query(max_length=255)] = None,
    label: Annotated[list[str], Query(max_length=5)] = [],  # noqa: B006 - FastAPI copies it
    period: Annotated[str, Query(pattern="^(1h|24h|7d|90d)$")] = "1h",
) -> list[dict]:
    """Figures' series (name repeatable) over the last hour, day, week or 90 days, at the period's resolution: of
    an instance, or of all (a gateway's from every worker); label key=value narrows them."""
    labels = dict(x.split("=", 1) for x in label if "=" in x)
    end = datetime.now(UTC)
    return metrics_store.Store(request.app.state.metrics_engine).query(
        component, instance, name, end - METRIC_PERIODS[period], end, labels
    )


@router.post("/frontends/report", status_code=204)
def frontend_report(
    request: Request, body: s.FrontendReportIn, frontend: Annotated[str | None, Header(alias=frontends.HEADER)] = None
) -> None:
    """A frontend's figures from its reporter, through its nginx, which names it (frontends.py)."""
    if not frontend or not frontends.INSTANCE.match(frontend):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"only through a frontend's nginx ({frontends.HEADER})")
    st = request.app.state
    frontends.record(st.valkey, st.keys, st.settings.valkey_prefix, frontend, body)


@admin.post("/browser", status_code=204)
def browser_report(body: s.BrowserReportIn, _: CurrentSession) -> None:
    """What the UI saw in this browser since its last report, as the API's figures (telemetry.py)."""
    for seconds in body.page_loads:
        telemetry.BROWSER_PAGE_LOAD.record(min(max(seconds, 0.0), 600.0))
    for seconds in body.calls:
        telemetry.BROWSER_CALLS.record(min(max(seconds, 0.0), 600.0))
    if body.failed:
        telemetry.BROWSER_FAILED.add(body.failed)


@admin.get("/topology", response_model=s.TopologyOut)
def get_topology(session: SessionDep, request: Request, _: AdminUser):
    """Every component and its state: API instances, PostgreSQL, Valkey, workers and their copies."""
    st = request.app.state
    return topology.topology(session, st.valkey, st.keys, st.settings, st.metrics_engine)


@admin.get("/workers", response_model=list[s.WorkerOut])
def list_workers(session: SessionDep, request: Request, _: AdminUser):
    return topology.workers(session, request.app.state.settings.worker_offline_seconds)


def _worker(session, request: Request, id: uuid.UUID) -> s.WorkerOut:
    return next(w for w in topology.workers(session, request.app.state.settings.worker_offline_seconds) if w.id == id)


@admin.patch("/workers/{id}", response_model=s.WorkerOut)
def update_worker(id: uuid.UUID, body: s.WorkerPatch, session: SessionDep, request: Request, _: AdminUser):
    """enabled: false takes the worker out (disabled, no new jobs; running ones finish); true puts it back,
    online, or down while one of its copies is failed. self_heal, self_heal_minutes: a down worker resyncs on
    its own every so many minutes. parallel_jobs: so many playbook jobs and syncs at a time. library_jobs,
    library_threads: a worker taking syncs runs so many Library jobs at a time, each importing so many versions at
    once. Null: from its CPUs and RAM. Its environment wins."""
    worker = get_or_404(session, m.Worker, id)
    if body.enabled is False:
        worker.state = "disabled"
    elif body.enabled is True and worker.state == "disabled":
        failed = session.scalars(
            select(func.count())
            .select_from(m.WorkerCopy)
            .where(m.WorkerCopy.worker_id == worker.id, m.WorkerCopy.status == "failed")
        ).one()
        worker.state = "down" if failed else "online"
    if body.self_heal is not None:
        worker.self_heal = body.self_heal
    if body.self_heal_minutes is not None:
        worker.self_heal_minutes = body.self_heal_minutes
    library = {"library_jobs", "library_threads"} & body.model_fields_set
    if library and worker.role not in ("all", "syncs"):
        raise HTTPException(status.HTTP_409_CONFLICT, "only workers that take syncs run Library jobs")
    for field in library | ({"parallel_jobs"} & body.model_fields_set):
        setattr(worker, field, getattr(body, field))
    commit(session)
    request.app.state.dispatcher.wake()
    return _worker(session, request, id)


@admin.post("/workers/{id}/resync", response_model=s.WorkerOut)
def resync_worker(id: uuid.UUID, session: SessionDep, request: Request, _: AdminUser):
    """The worker copies every project again at its next heartbeat; once all copies are ok, a down worker is
    online again."""
    worker = get_or_404(session, m.Worker, id)
    if worker.role not in ("playbooks",):
        raise HTTPException(status.HTTP_409_CONFLICT, "only workers that copy (role playbooks) resync")
    worker.resync_requested_at = datetime.now(UTC)
    commit(session)
    return _worker(session, request, id)


@admin.delete("/workers/{id}", status_code=204)
def delete_worker(id: uuid.UUID, session: SessionDep, request: Request, _: AdminUser):
    """Forgets a worker that's gone for good; it registers again if it comes back."""
    worker = get_or_404(session, m.Worker, id)
    session.delete(worker)
    commit(session)
    request.app.state.dispatcher.wake()
    return Response(status_code=204)


# --- worker zones (zones.py) ---------------------------------------------------------------------

_ZONED = (
    m.Inventory,
    m.Host,
    m.Group,
    m.InventorySource,
    m.HostSource,
    m.GroupSource,
    m.LibraryRemoteSource,
)


def _zones_out(session, zones: list[m.Zone]) -> list[s.ZoneOut]:
    ids = [z.id for z in zones]
    workers: dict[uuid.UUID, list[str]] = {}
    used: dict[uuid.UUID, int] = {}
    if ids:
        for zid, name in session.execute(
            select(m.Worker.zone_id, m.Worker.name).where(m.Worker.zone_id.in_(ids)).order_by(m.Worker.name)
        ):
            workers.setdefault(zid, []).append(name)
        for model in _ZONED:
            for zid, n in session.execute(
                select(model.zone_id, func.count()).where(model.zone_id.in_(ids)).group_by(model.zone_id)
            ):
                used[zid] = used.get(zid, 0) + n
        for zid, n in session.execute(
            select(m.InventorySource.all_zone_id, func.count())
            .where(m.InventorySource.all_zone_id.in_(ids))
            .group_by(m.InventorySource.all_zone_id)
        ):
            used[zid] = used.get(zid, 0) + n
    return [
        s.ZoneOut(
            id=z.id,
            name=z.name,
            description=z.description,
            workers=workers.get(z.id, []),
            used=used.get(z.id, 0),
            created_at=z.created_at,
        )
        for z in zones
    ]


@admin.get("/zones", response_model=list[s.ZoneOut])
def list_zones(session: SessionDep, _: CurrentSession):
    """For everyone signed in: any inventory may be set to any zone."""
    return _zones_out(session, list(session.scalars(select(m.Zone).order_by(m.Zone.name))))


@admin.post("/zones", response_model=s.ZoneOut, status_code=201)
def create_zone(body: s.ZoneIn, session: SessionDep, _: AdminUser):
    zone = m.Zone(id=uuid.uuid4(), **body.model_dump())
    session.add(zone)
    commit(session, unique="a zone of this name already exists")
    return _zones_out(session, [zone])[0]


@admin.patch("/zones/{id}", response_model=s.ZoneOut)
def update_zone(id: uuid.UUID, body: s.ZonePatch, session: SessionDep, request: Request, _: AdminUser):
    """A new name: its workers' GLODRIK_WORKER_ZONE must follow, or their next heartbeat makes the old one again."""
    zone = get_or_404(session, m.Zone, id)
    _no_nulls(body, "name", "description")
    apply(zone, body)
    commit(session, unique="a zone of this name already exists")
    return _zones_out(session, [zone])[0]


@admin.delete("/zones/{id}", status_code=204)
def delete_zone(id: uuid.UUID, session: SessionDep, _: AdminUser):
    """Only a zone nothing is set to and no worker is in."""
    return delete(
        session,
        get_or_404(session, m.Zone, id),
        "workers are in it, or inventories, hosts, groups or sources are set to it",
    )


def zone_for_worker(session, name: str | None) -> uuid.UUID | None:
    """The zone a worker's heartbeat names, made if it's new (a worker set up before an admin made it)."""
    if name is None:
        return None
    found = session.scalar(select(m.Zone.id).where(m.Zone.name == name))
    if found is None:
        session.execute(
            pg_insert(m.Zone).values(id=uuid.uuid4(), name=name).on_conflict_do_nothing(index_elements=["name"])
        )
        found = session.scalar(select(m.Zone.id).where(m.Zone.name == name))
    return found


@admin.delete("/api-hosts/{name}", status_code=204)
def delete_api_host(name: str, session: SessionDep, _: AdminUser):
    """Forgets an API host that's gone for good, so its version no longer holds Glodrik's level back; it's known
    again if it comes back."""
    host = session.get(m.ApiHost, name)
    if host is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API host not found")
    session.delete(host)
    commit(session)
    return Response(status_code=204)


@admin.post("/organizations", response_model=s.OrganizationOut, status_code=201)
def create_organization(body: s.OrganizationIn, session: SessionDep, request: Request, _: AdminUser):
    # The organization's own Library comes first in its Galaxy servers.
    org = m.Organization(id=uuid.uuid4(), galaxy_credential_ids=[LIBRARY_SERVER], **body.model_dump())
    session.add(org)
    commit(session)
    environments.ensure_built_in(session, request.app.state.settings.management_ee, org.id)
    commit(session)
    return with_access(org, ALL_CAPS)


@admin.get("/organizations/{id}", response_model=s.OrganizationOut)
def get_organization(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    org = get_or_404(session, m.Organization, id)
    _need_org(acc, id, VIEW)
    return _org_out(acc, [org])[0]


@admin.get("/organizations/{id}/history", response_model=s.AuditOut)
def organization_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: Literal["notifications", "access"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The organization's own changes and its roles (its Details), newest first; topic: only its roles (its
    Permissions tab) or its own notification subscriptions (its Notifications tab), not those of its teams,
    folders, templates, projects and inventories. For everyone who sees the organization."""
    get_or_404(session, m.Organization, id)
    _need_org(acc, id, VIEW)
    A = m.AuditEntry
    if topic == "notifications":
        return _history(
            session,
            and_(A.object_type == "notification_subscription", A.parent_id.is_(None), A.organization_id == id),
            limit,
            offset,
        )
    return _history(session, _own_and_grants("organization", id, topic), limit, offset)


def _member_ids(org_id: uuid.UUID):
    """The organization's members: in one of its groups, or with a role of their own in it."""
    in_groups = (
        select(m.user_group_members.c.user_id)
        .join(m.UserGroup, m.UserGroup.id == m.user_group_members.c.user_group_id)
        .where(m.UserGroup.organization_id == org_id)
    )
    with_roles = select(m.Grant.user_id).where(
        m.Grant.organization_id == org_id, m.Grant.user_id.is_not(None), m.Grant.role != REMOVAL
    )
    return in_groups.union(with_roles)


@admin.get("/organizations/{id}/members", response_model=list[s.OrgMemberOut])
def organization_members(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Who is in the organization (its Members tab), for everyone who sees it: each with their groups there and
    their own roles on the places the user sees; the last sign-in only for organization admins."""
    get_or_404(session, m.Organization, id)
    _need_org(acc, id, VIEW)
    admin_ = ADMIN in acc.org(id)
    users = session.scalars(select(m.User).where(m.User.id.in_(_member_ids(id))).order_by(m.User.username)).all()
    groups: dict[uuid.UUID, list[s.OrgMemberGroup]] = {}
    for uid, gid, name, source in session.execute(
        select(m.user_group_members.c.user_id, m.UserGroup.id, m.UserGroup.name, m.user_group_members.c.source)
        .join(m.UserGroup, m.UserGroup.id == m.user_group_members.c.user_group_id)
        .where(m.UserGroup.organization_id == id)
        .order_by(m.UserGroup.name)
    ):
        groups.setdefault(uid, []).append(s.OrgMemberGroup(id=gid, name=name, source=source))
    roles: dict[uuid.UUID, list[s.GrantOut]] = {}
    seen: dict[tuple[str, uuid.UUID], bool] = {}
    for g in session.scalars(select(m.Grant).where(m.Grant.organization_id == id, m.Grant.user_id.is_not(None))):
        if g.scope not in seen:
            try:
                _scope(session, acc, *g.scope, VIEW)
                seen[g.scope] = True
            except HTTPException:
                seen[g.scope] = False
        if seen[g.scope] and g.user_id is not None:
            roles.setdefault(g.user_id, []).append(_grant_out(g))

    def order(x):
        return (x.scope_type != "organization", x.scope_type, x.scope_name or "")

    return [
        s.OrgMemberOut(
            user_id=u.id,
            username=u.username,
            name=u.name,
            disabled=u.disabled,
            last_login_at=u.last_login_at if admin_ else None,
            groups=groups.get(u.id, []),
            roles=sorted(roles.get(u.id, []), key=order),
        )
        for u in users
    ]


@admin.delete("/organizations/{id}/members/{user_id}", status_code=204)
def remove_organization_member(id: uuid.UUID, user_id: uuid.UUID, session: SessionDep, acc: AccessDep) -> Response:
    """Takes the user out of the organization's groups and their own roles in it, for organization admins. Not
    while a directory group makes them a member: the next sign-in would put them back."""
    org = get_or_404(session, m.Organization, id)
    _need_org(acc, id, ADMIN)
    user = session.get(m.User, user_id)
    if user is None or user_id not in set(session.scalars(_member_ids(id))):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such member")
    memberships = session.execute(
        select(m.UserGroup, m.user_group_members.c.source)
        .join(m.user_group_members, m.user_group_members.c.user_group_id == m.UserGroup.id)
        .where(m.UserGroup.organization_id == id, m.user_group_members.c.user_id == user_id)
    ).all()
    directory = sorted(g.name for g, source in memberships if source == "oidc")
    if directory:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"a member through the directory ({', '.join(directory)}); change it there"
        )
    for g, _ in memberships:
        session.execute(
            m.user_group_members.delete().where(
                m.user_group_members.c.user_group_id == g.id, m.user_group_members.c.user_id == user_id
            )
        )
        audit.record(
            session,
            "user_group.member_removed",
            "user_group",
            g.id,
            g.name,
            {"user": user.username},
            organization_id=org.id,
        )
    for grant in session.scalars(select(m.Grant).where(m.Grant.organization_id == id, m.Grant.user_id == user_id)):
        session.delete(grant)
    commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin.get("/organizations/{id}/summary", response_model=s.PlaceSummary)
def organization_summary(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """What the organization holds, as far as the user sees it: its Details' counts."""
    get_or_404(session, m.Organization, id)
    _need_org(acc, id, VIEW)
    teams = [t for t in session.scalars(select(m.Team).where(m.Team.organization_id == id)) if acc.sees_team(t.id)]
    groups = session.scalar(select(func.count()).select_from(m.UserGroup).where(m.UserGroup.organization_id == id))
    return _place_summary(session, acc, id, None, teams=len(teams), groups=groups)


def _place_summary(session, acc, organization: uuid.UUID, team: uuid.UUID | None, **extra) -> s.PlaceSummary:
    """The templates, folders and owned objects of an organization (with its teams) or a team the user sees."""
    T = m.Template
    stmt = (
        select(T).where(T.team_id == team)
        if team
        else select(T).join(m.Team).where(m.Team.organization_id == organization)
    )
    templates = sum(1 for t in session.scalars(stmt) if VIEW in acc.template(t))
    F = m.Folder
    fstmt = (
        select(F.id).where(F.team_id == team)
        if team
        else select(F.id).join(m.Team).where(m.Team.organization_id == organization)
    )
    folders = sum(1 for fid in session.scalars(fstmt) if VIEW in acc.folder(fid))
    owned = {
        kind: sum(
            not getattr(x, "built_in", False)
            for x in _list_owned(session, acc, kind, None if team else organization, team)
        )
        for kind in ("project", "inventory", "credential", "execution_environment", "notifier")
    }
    return s.PlaceSummary(
        templates=templates,
        folders=folders,
        projects=owned["project"],
        inventories=owned["inventory"],
        credentials=owned["credential"],
        environments=owned["execution_environment"],
        notifiers=owned["notifier"],
        **extra,
    )


@admin.patch("/organizations/{id}", response_model=s.OrganizationOut)
def update_organization(id: uuid.UUID, body: s.OrganizationPatch, session: SessionDep, acc: AccessDep):
    org = get_or_404(session, m.Organization, id)
    _need_org(acc, id, ADMIN)
    _no_nulls(body, "name", "description", "galaxy_credential_ids", "default_vault_credential_ids")
    if body.galaxy_credential_ids is not None:
        ids = body.galaxy_credential_ids
        if len(set(ids)) != len(ids):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "galaxy_credential_ids: listed twice")
        current = {uuid.UUID(str(x)) for x in org.galaxy_credential_ids if x != LIBRARY_SERVER}
        for cid in ids:
            if isinstance(cid, str):  # LIBRARY_SERVER
                continue
            cred = use_ref(
                session, acc, "credential", cid, "galaxy_credential_ids", id, current=cid if cid in current else None
            )
            if cred.kind != "galaxy":
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "galaxy_credential_ids: not a Galaxy credential"
                )
        org.galaxy_credential_ids = [str(x) for x in ids]
    if "default_credential_id" in body.model_fields_set:
        _machine_credential(
            session, acc, body.default_credential_id, "default_credential_id", id, org.default_credential_id
        )
    if body.default_vault_credential_ids is not None:
        org.default_vault_credentials = vault_credentials(
            session,
            acc,
            body.default_vault_credential_ids,
            id,
            set(org.default_vault_credential_ids),
            "default_vault_credential_ids",
        )
    if "default_execution_environment_id" in body.model_fields_set:
        use_ref(
            session,
            acc,
            "execution_environment",
            body.default_execution_environment_id,
            "default_execution_environment_id",
            id,
            current=org.default_execution_environment_id,
        )
    apply(org, body, skip=("galaxy_credential_ids", "default_vault_credential_ids"))
    commit(session)
    return with_access(org, acc.org(id))


@admin.delete("/organizations/{id}", status_code=204)
def delete_organization(id: uuid.UUID, session: SessionDep, _: AdminUser):
    """Only empty organizations (no teams, no objects of their own but the built-in execution environment and
    project); their jobs go with them."""
    org = get_or_404(session, m.Organization, id)
    E = m.ExecutionEnvironment
    built_in = session.scalars(select(E).where(E.organization_id == id, E.built_in)).all()
    P = m.Project
    for p in session.scalars(select(P).where(P.organization_id == id, P.kind == "built_in")).all():
        session.delete(p)
    if built_in:
        try:
            if org.default_execution_environment_id in {ee.id for ee in built_in}:
                org.default_execution_environment_id = None
                session.flush()
            for ee in built_in:
                session.delete(ee)
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, "organization is not empty") from None
    return delete(session, org, "organization is not empty")


@admin.get("/teams", response_model=list[s.TeamOut])
def list_teams(session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None):
    """The teams the user can see, or see anything in."""
    stmt = select(m.Team).order_by(m.Team.name)
    if organization is not None:
        stmt = stmt.where(m.Team.organization_id == organization)
    return [with_access(t, acc.team(t.id)) for t in session.scalars(stmt) if acc.sees_team(t.id)]


@admin.post("/teams", response_model=s.TeamOut, status_code=201)
def create_team(body: s.TeamIn, session: SessionDep, acc: AccessDep):
    """Needs admin on the organization."""
    ref(session, m.Organization, body.organization_id, "organization_id")
    _need_org(acc, body.organization_id, ADMIN)
    team = m.Team(id=uuid.uuid4(), **body.model_dump())
    session.add(team)
    commit(session)
    commands.ensure_team(session, team)
    commit(session)
    acc._team_orgs = None
    return with_access(team, acc.team(team.id))


@admin.get("/teams/{id}", response_model=s.TeamOut)
def get_team(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    team = get_or_404(session, m.Team, id)
    _need_team(acc, id, VIEW)
    return with_access(team, acc.team(id))


@admin.get("/teams/{id}/history", response_model=s.AuditOut)
def team_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: HistoryTopic | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The team's own changes and its roles, newest first; topic: only its roles or its notification
    subscriptions. For everyone who sees the team."""
    get_or_404(session, m.Team, id)
    _need_team(acc, id, VIEW)
    return _history(session, _own_and_grants("team", id, topic), limit, offset)


@admin.get("/teams/{id}/summary", response_model=s.PlaceSummary)
def team_summary(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """What the team holds, as far as the user sees it: its Details' counts."""
    team = get_or_404(session, m.Team, id)
    _need_team(acc, id, VIEW)
    return _place_summary(session, acc, team.organization_id, id)


@admin.patch("/teams/{id}", response_model=s.TeamOut)
def update_team(id: uuid.UUID, body: s.TeamPatch, session: SessionDep, acc: AccessDep):
    team = get_or_404(session, m.Team, id)
    _need_team(acc, id, ADMIN)
    _no_nulls(body, "name", "description", "default_vault_credential_ids")
    if "default_credential_id" in body.model_fields_set:
        _machine_credential(
            session,
            acc,
            body.default_credential_id,
            "default_credential_id",
            team.organization_id,
            team.default_credential_id,
        )
    if body.default_vault_credential_ids is not None:
        team.default_vault_credentials = vault_credentials(
            session,
            acc,
            body.default_vault_credential_ids,
            team.organization_id,
            set(team.default_vault_credential_ids),
            "default_vault_credential_ids",
        )
    if "default_execution_environment_id" in body.model_fields_set:
        use_ref(
            session,
            acc,
            "execution_environment",
            body.default_execution_environment_id,
            "default_execution_environment_id",
            team.organization_id,
            current=team.default_execution_environment_id,
        )
    apply(team, body, skip=("default_vault_credential_ids",))
    commit(session)
    return with_access(team, acc.team(id))


@admin.delete("/teams/{id}", status_code=204)
def delete_team(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Only empty teams (no folders, templates or other objects); their jobs stay with the organization.
    Needs admin on the organization."""
    team = get_or_404(session, m.Team, id)
    _need_team(acc, id, VIEW)
    _need_org(acc, team.organization_id, ADMIN)
    if team.system:
        raise HTTPException(status.HTTP_409_CONFLICT, "Glodrik's own team can't be deleted")
    # Its Run commands goes with it; if the team isn't empty, delete() rolls that back too.
    for t in session.scalars(select(m.Template).where(m.Template.team_id == id, m.Template.built_in.is_not(None))):
        session.delete(t)
    return delete(session, team, "team is not empty")


# --- groups and grants (access.py) -------------------------------------------------------


@admin.get("/groups", response_model=list[s.UserGroupOut])
def list_user_groups(session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None):
    """Groups of the user's organizations (for granting); organization: only that one's."""
    stmt = select(m.UserGroup).order_by(m.UserGroup.name)
    if organization is not None:
        stmt = stmt.where(m.UserGroup.organization_id == organization)
    groups = [g for g in session.scalars(stmt) if acc.sees_org(g.organization_id)]
    G = m.user_group_members.c
    counts: dict[uuid.UUID, int] = (
        dict(
            session.execute(
                select(G.user_group_id, func.count())
                .where(G.user_group_id.in_([g.id for g in groups]))
                .group_by(G.user_group_id)
            ).all()
        )
        if groups
        else {}
    )
    for g in groups:
        g.member_count = counts.get(g.id, 0)
    return [with_access(g, acc.org(g.organization_id) & {VIEW, ADMIN} | {VIEW}) for g in groups]


def _user_group(session, acc, id: uuid.UUID, cap: str) -> m.UserGroup:
    g = session.get(m.UserGroup, id)
    if g is None or not acc.sees_org(g.organization_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "group not found")
    _need_org(acc, g.organization_id, cap)
    return with_access(g, acc.org(g.organization_id) & {VIEW, ADMIN} | {VIEW})


@admin.post("/groups", response_model=s.UserGroupOut, status_code=201)
def create_user_group(body: s.UserGroupIn, session: SessionDep, acc: AccessDep):
    """Needs admin on the organization, as all changes to groups and their members."""
    ref(session, m.Organization, body.organization_id, "organization_id")
    _need_org(acc, body.organization_id, ADMIN)
    g = m.UserGroup(id=uuid.uuid4(), **body.model_dump())
    session.add(g)
    commit(session)
    return with_access(g, {VIEW, ADMIN})


@admin.get("/groups/{id}", response_model=s.UserGroupOut)
def get_user_group(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _user_group(session, acc, id, VIEW)


@admin.get("/groups/{id}/history", response_model=s.AuditOut)
def user_group_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The group's own changes, its members added and removed, newest first. For everyone who sees the group."""
    _user_group(session, acc, id, VIEW)
    return _history(session, _own_and_grants("user_group", id), limit, offset)


@admin.get("/groups/{id}/grants", response_model=list[s.GrantOut])
def user_group_grants(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The roles the group has, on the scopes the user sees (its Roles tab)."""
    _user_group(session, acc, id, VIEW)
    out = []
    for g in session.scalars(select(m.Grant).where(m.Grant.group_id == id)):
        kind, scope_id = g.scope
        try:
            _scope(session, acc, kind, scope_id, VIEW)
        except HTTPException:
            continue
        out.append(_grant_out(g))
    return sorted(out, key=lambda x: (x.scope_type != "organization", x.scope_type, x.scope_name or ""))


@admin.patch("/groups/{id}", response_model=s.UserGroupOut)
def update_user_group(id: uuid.UUID, body: s.UserGroupPatch, session: SessionDep, acc: AccessDep):
    g = _user_group(session, acc, id, ADMIN)
    _no_nulls(body, "name", "description")
    apply(g, body)
    commit(session)
    return g


@admin.delete("/groups/{id}", status_code=204)
def delete_user_group(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Its grants go with it."""
    return delete(session, _user_group(session, acc, id, ADMIN))


def _members(session, group_id: uuid.UUID) -> list[s.MemberOut]:
    rows = session.execute(
        select(m.User, m.user_group_members.c.source)
        .join(m.user_group_members, m.user_group_members.c.user_id == m.User.id)
        .where(m.user_group_members.c.user_group_id == group_id)
        .order_by(m.User.username)
    )
    return [s.MemberOut(user_id=u.id, username=u.username, name=u.name, source=source) for u, source in rows]


@admin.get("/groups/{id}/members", response_model=list[s.MemberOut])
def list_members(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    _user_group(session, acc, id, VIEW)
    return _members(session, id)


@admin.post("/groups/{id}/members", response_model=list[s.MemberOut], status_code=201)
def add_member(id: uuid.UUID, body: s.MemberIn, session: SessionDep, acc: AccessDep):
    """Adds a user by username; a member already is one. Makes them a member of the organization."""
    g = _user_group(session, acc, id, ADMIN)
    user = session.scalar(select(m.User).where(m.User.username == body.username))
    if user is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "username: no such user")
    exists = session.execute(
        select(m.user_group_members).where(
            m.user_group_members.c.user_group_id == id, m.user_group_members.c.user_id == user.id
        )
    ).first()
    if not exists:
        session.execute(m.user_group_members.insert().values(user_group_id=id, user_id=user.id, source="local"))
        audit.record(
            session,
            "user_group.member_added",
            "user_group",
            g.id,
            g.name,
            {"user": user.username},
            organization_id=g.organization_id,
        )
        commit(session)
    return _members(session, id)


@admin.delete("/groups/{id}/members/{user_id}", status_code=204)
def remove_member(id: uuid.UUID, user_id: uuid.UUID, session: SessionDep, acc: AccessDep) -> Response:
    g = _user_group(session, acc, id, ADMIN)
    removed: Any = session.execute(
        m.user_group_members.delete().where(
            m.user_group_members.c.user_group_id == id, m.user_group_members.c.user_id == user_id
        )
    )
    if removed.rowcount:
        who = session.get(m.User, user_id)
        audit.record(
            session,
            "user_group.member_removed",
            "user_group",
            g.id,
            g.name,
            {"user": who.username if who else str(user_id)},
            organization_id=g.organization_id,
        )
    commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


SCOPE_MODELS = {
    "organization": m.Organization,
    "team": m.Team,
    "folder": m.Folder,
    "template": m.Template,
    **OWNED_KINDS,
}


def _scope(session, acc, kind: str, id: uuid.UUID, cap: str):
    """The scope object and its organization; 404 unless the user can see it, 403 without cap."""
    obj = session.get(SCOPE_MODELS[kind], id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{kind} not found")
    if kind == "organization":
        _need_org(acc, id, cap)
        return obj, id
    if kind == "team":
        _need_team(acc, id, cap)
        if VIEW not in acc.team(id):  # seeing only something in the team isn't seeing the team
            raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed: needs view on the team")
        return obj, obj.organization_id
    need(acc.scope(kind, obj), cap, kind)
    if kind in ("folder", "template"):
        return obj, acc.team_org(obj.team_id)
    return obj, obj.organization_id


def _ancestors(session, kind: str, obj) -> list[tuple[str, uuid.UUID]]:
    """The scopes a grant on obj inherits from, nearest first."""
    out: list[tuple[str, uuid.UUID]] = []
    if kind == "template":
        folder_id, team_id = obj.folder_id, obj.team_id
    elif kind == "folder":
        folder_id, team_id = obj.parent_id, obj.team_id
    elif kind in OWNED_KINDS:
        folder_id, team_id = None, obj.team_id
    elif kind == "team":
        return [("organization", obj.organization_id)]
    else:
        return []
    while folder_id is not None:
        out.append(("folder", folder_id))
        folder_id = session.get(m.Folder, folder_id).parent_id
    if team_id is not None:
        out.append(("team", team_id))
        out.append(("organization", session.get(m.Team, team_id).organization_id))
    else:
        out.append(("organization", obj.organization_id))
    return out


SCOPE_MODELS = {
    "organization": m.Organization,
    "team": m.Team,
    "folder": m.Folder,
    "template": m.Template,
    **OWNED_KINDS,
}


def _grant_out(g: m.Grant, inherited: bool = False) -> s.GrantOut:
    kind, id = g.scope
    session = object_session(g)
    scope = session.get(SCOPE_MODELS[kind], id) if session is not None else None
    return s.GrantOut(
        id=g.id,
        organization_id=g.organization_id,
        role=g.role,
        removes=g.removes,
        scope_type=kind,
        scope_id=id,
        user_id=g.user_id,
        username=g.user.username if g.user else None,
        group_id=g.group_id,
        group_name=g.group.name if g.group else None,
        inherited=inherited,
        grantee_team_id=g.grantee_team_id,
        grantee_team_name=g.grantee_team.name if g.grantee_team else None,
        user_display_name=(g.user.name or None) if g.user else None,
        group_member_count=len(g.group.members) if g.group else None,
        scope_name=getattr(scope, "name", None),
    )


def _grants_on(session, kind: str, id: uuid.UUID):
    stmt = select(m.Grant)
    if kind == "organization":
        stmt = stmt.where(
            m.Grant.organization_id == id, *[getattr(m.Grant, f"{x}_id").is_(None) for x in m.GRANT_SCOPES]
        )
    else:
        stmt = stmt.where(getattr(m.Grant, f"{kind}_id") == id)
    return session.scalars(stmt.order_by(m.Grant.created_at)).all()


@admin.get("/grants", response_model=list[s.GrantOut])
def list_grants(
    session: SessionDep,
    acc: AccessDep,
    scope_type: Annotated[str, Query(pattern=s.SCOPE_PATTERN)],
    scope_id: uuid.UUID,
    inherited: bool = False,
):
    """Who has which role on a scope; inherited: also those from the scopes above it (organization, team,
    folders), and the system admins (scope_type "system"), marked as inherited. Visible to whoever can see the
    scope."""
    obj, org_id = _scope(session, acc, scope_type, scope_id, VIEW)
    out = [_grant_out(g) for g in _grants_on(session, scope_type, scope_id)]
    if inherited:
        for kind, id in _ancestors(session, scope_type, obj):
            out += [_grant_out(g, inherited=True) for g in _grants_on(session, kind, id)]
        out += [
            _system_admin_out(u, org_id)
            for u in session.scalars(
                select(m.User).where(m.User.is_admin, m.User.disabled.is_(False)).order_by(m.User.username)
            )
        ]
    return out


def _system_admin_out(u: m.User, org_id: uuid.UUID) -> s.GrantOut:
    """A system admin as an inherited admin role: not a grant, so not changed or removed here."""
    return s.GrantOut(
        id=u.id,
        organization_id=org_id,
        role="admin",
        scope_type="system",
        scope_id=uuid.UUID(int=0),
        user_id=u.id,
        username=u.username,
        group_id=None,
        group_name=None,
        inherited=True,
        user_display_name=u.name or None,
    )


def _new_grant(session, org_id: uuid.UUID, scope_type: str, scope_id: uuid.UUID, body) -> m.Grant:
    """A grant for body's principal (user_id, username or group_id) and role, added to the session."""
    principals = [x for x in (body.user_id, body.username, body.group_id, body.grantee_team_id) if x is not None]
    if len(principals) != 1:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "one of user_id, username, group_id or grantee_team_id"
        )
    grant = m.Grant(id=uuid.uuid4(), organization_id=org_id, role=body.role, removes=_removes(body.role, body.removes))
    if body.grantee_team_id is not None:
        if grant.removes:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "removes: only for users or groups")
        _share_check(session, org_id, scope_type, scope_id, body.grantee_team_id, body.role)
        grant.grantee_team_id = body.grantee_team_id
    elif body.group_id is not None:
        group = session.get(m.UserGroup, body.group_id)
        if group is None or group.organization_id != org_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "group_id: no such group in the organization")
        grant.group_id = group.id
    else:
        user = (
            session.get(m.User, body.user_id)
            if body.user_id is not None
            else session.scalar(select(m.User).where(m.User.username == body.username))
        )
        if user is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"user: no such user{f' {body.username}' if body.username else ''}",
            )
        grant.user_id = user.id
    if scope_type != "organization":
        setattr(grant, f"{scope_type}_id", scope_id)
        if _of_system_team(session, scope_type, scope_id):
            raise HTTPException(status.HTTP_409_CONFLICT, "only system administrators can see Glodrik's own team")
    session.add(grant)
    return grant


def _of_system_team(session, scope_type: str, scope_id: uuid.UUID) -> bool:
    model = {"team": m.Team, "folder": m.Folder, "template": m.Template, **OWNED_KINDS}[scope_type]
    team_id = scope_id if model is m.Team else session.get(model, scope_id).team_id
    return team_id is not None and session.get(m.Team, team_id).system


DUPLICATE_GRANT = "this user, group or team already has a role or removal here; change that one"


def _removes(role: str, removes: list[str] | None) -> list[str] | None:
    """The restricted capabilities in their usual order."""
    if role == REMOVAL and not removes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "removes: the capabilities to take away")
    return [c for c in REMOVABLE if c in removes] if removes else None


LIBRARY_SERVER = "library"  # the organization's own Library in its Galaxy servers (galaxy_credential_ids)
SHAREABLE = ("credential", "gateway", "inventory", "project", "execution_environment", "namespace")


def _share_check(
    session, org_id: uuid.UUID, scope_type: str, scope_id: uuid.UUID, team_id: uuid.UUID, role: str
) -> None:
    """Sharing with a team: a team's credential, gateway, inventory, project or execution environment, with another
    team of its organization, for use."""
    if scope_type not in SHAREABLE:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "grantee_team_id: only credentials, gateways, inventories, projects, execution environments and "
            "Library namespaces are shared with teams",
        )
    if role != "use":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "grantee_team_id: a team gets use, nothing else")
    team = session.get(m.Team, team_id)
    if team is None or team.organization_id != org_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "grantee_team_id: no such team in the organization")
    owner = session.get(SCOPE_MODELS[scope_type], scope_id).team_id
    if owner is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "grantee_team_id: the organization's objects are every team's already",
        )
    if owner == team_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "grantee_team_id: the team owns it")


@admin.post("/grants", response_model=s.GrantOut, status_code=201)
def create_grant(body: s.GrantIn, session: SessionDep, acc: AccessDep):
    """Needs admin on the scope. The group must be in the scope's organization; a user can be anyone,
    and becomes a member of the organization."""
    _, org_id = _scope(session, acc, body.scope_type, body.scope_id, ADMIN)
    grant = _new_grant(session, org_id, body.scope_type, body.scope_id, body)
    commit(session, unique=DUPLICATE_GRANT)
    session.refresh(grant)
    return _grant_out(grant)


@admin.post("/grants/batch", response_model=list[s.GrantOut], status_code=201)
def create_grants(body: s.GrantsIn, session: SessionDep, acc: AccessDep):
    """Several grants on one scope, all or none (the grant access page). As POST /grants each."""
    _, org_id = _scope(session, acc, body.scope_type, body.scope_id, ADMIN)
    seen = set()
    for g in body.grants:
        key = g.grantee_team_id or g.group_id or g.user_id or g.username
        if key in seen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} is in the list twice")
        seen.add(key)
    grants = [_new_grant(session, org_id, body.scope_type, body.scope_id, g) for g in body.grants]
    commit(session, unique=DUPLICATE_GRANT)
    for grant in grants:
        session.refresh(grant)
    return [_grant_out(grant) for grant in grants]


MAX_CANDIDATES = 10


@admin.get("/grants/candidates", response_model=list[s.UserBrief])
def grant_candidates(
    session: SessionDep,
    acc: AccessDep,
    scope_type: Annotated[str, Query(pattern=s.SCOPE_PATTERN)],
    scope_id: uuid.UUID,
    q: Annotated[str, Query(max_length=63)] = "",
):
    """Users to grant a role on the scope to, for admins of it: members of its organization (a role or a
    group there) whose username or name contains q (without q: the first ones by username), and anyone
    whose username is q. Granting by username already reaches anyone, so the exact match tells nothing
    more; other users aren't listed."""
    _, org_id = _scope(session, acc, scope_type, scope_id, ADMIN)
    U = m.User
    in_groups = (
        select(m.user_group_members.c.user_id)
        .join(m.UserGroup, m.UserGroup.id == m.user_group_members.c.user_group_id)
        .where(m.UserGroup.organization_id == org_id)
    )
    with_roles = select(m.Grant.user_id).where(m.Grant.organization_id == org_id, m.Grant.user_id.is_not(None))
    like = contains(q.strip())
    members = session.scalars(
        select(U)
        .where(
            U.id.in_(in_groups) | U.id.in_(with_roles),
            U.username.ilike(like, escape="\\") | U.name.ilike(like, escape="\\"),
        )
        .order_by(U.username)
        .limit(MAX_CANDIDATES)
    ).all()
    exact = session.scalar(select(U).where(U.username == q.strip().lower())) if q.strip() else None
    if exact is not None and exact not in members:
        members = [exact, *members][:MAX_CANDIDATES]
    return members


def _grant(session, acc, id: uuid.UUID) -> m.Grant:
    """A grant the user may change: admin on its scope."""
    g = session.get(m.Grant, id)
    if g is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "grant not found")
    kind, scope_id = g.scope
    _scope(session, acc, kind, scope_id, ADMIN)
    return g


@admin.patch("/grants/{id}", response_model=s.GrantOut)
def update_grant(id: uuid.UUID, body: s.GrantPatch, session: SessionDep, acc: AccessDep):
    g = _grant(session, acc, id)
    _no_nulls(body, "role", "removes")
    if body.role is not None and (body.role == REMOVAL) != (g.role == REMOVAL):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "role: a removal stays a removal, a role a role; delete it instead"
        )
    if body.role is not None:
        if g.grantee_team_id is not None and body.role != "use":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "role: a team gets use, nothing else")
        g.role = body.role
    if body.removes is not None:
        if g.grantee_team_id is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "removes: only for users or groups")
        g.removes = _removes(g.role, body.removes)
    commit(session)
    return _grant_out(g)


@admin.delete("/grants/{id}", status_code=204)
def delete_grant(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return delete(session, _grant(session, acc, id))


def _no_nulls(body, *fields: str) -> None:
    for field in fields:
        if field in body.model_fields_set and getattr(body, field) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: can't be null")


def _owner(session, acc, body: s.OwnerIn) -> dict:
    """organization_id and team_id for a new object, from its team or its organization. Needs edit there."""
    if body.team_id is not None:
        team = ref(session, m.Team, body.team_id, "team_id")
        if body.organization_id is not None and body.organization_id != team.organization_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "organization_id: the team is in another organization"
            )
        _need_team(acc, team.id, EDIT)
        return {"organization_id": team.organization_id, "team_id": team.id}
    if body.organization_id is not None:
        ref(session, m.Organization, body.organization_id, "organization_id")
        _need_org(acc, body.organization_id, EDIT)
        return {"organization_id": body.organization_id, "team_id": None}
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "team_id or organization_id is required")


def _move_owner(session, acc, obj, body: s.OwnerPatch) -> None:
    """Another team of the same organization, or the organization itself (team_id null). Needs edit there."""
    if "team_id" not in body.model_fields_set or body.team_id == obj.team_id:
        return
    if body.team_id is not None:
        team = ref(session, m.Team, body.team_id, "team_id")
        if team.organization_id != obj.organization_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "team_id: in another organization")
        _need_team(acc, team.id, EDIT)
    else:
        _need_org(acc, obj.organization_id, EDIT)
    obj.team_id = body.team_id


def ref_in(session, model: type[T], id: uuid.UUID | None, field: str, organization_id: uuid.UUID) -> T | None:
    """Like ref(), and the object must belong to the organization: references never cross organizations."""
    obj: Any = ref(session, model, id, field)
    if obj is not None and obj.organization_id != organization_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: in another organization")
    return obj


def use_ref(
    session,
    acc,
    kind: str,
    id: uuid.UUID | None,
    field: str,
    organization_id: uuid.UUID,
    current: uuid.UUID | None = None,
    caps: tuple[str, ...] = (USE,),
):
    """A reference to an owned object: in the organization, and with use on it (or one of caps). Keeping a reference
    that's already there (current) needs no use, so editing other fields stays possible."""
    obj = ref_in(session, OWNED_KINDS[kind], id, field, organization_id)
    if obj is not None and id != current:
        has = acc.owned(kind, obj)
        if VIEW not in has:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: not found")
        if any(c in has for c in caps):
            return obj
        if isinstance(acc, TeamAccess):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{field}: the template's team may not use it: share it with the team",
            )
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"not allowed: needs {' or '.join(caps)} on {field}")
    return obj


def _owned_filter(stmt, model, organization: uuid.UUID | None, team: uuid.UUID | None):
    if organization is not None:
        stmt = stmt.where(model.organization_id == organization)
    if team is not None:
        stmt = stmt.where(model.team_id == team)
    return stmt


def _list_owned(session, acc, kind: str, organization, team):
    """organization, team: only those owned by the organization (including its teams) or the team."""
    model = OWNED_KINDS[kind]
    stmt = _owned_filter(select(model), model, organization, team).order_by(model.name)
    out = []
    for obj in session.scalars(stmt):
        caps = acc.owned(kind, obj)
        if VIEW in caps:
            out.append(with_access(obj, caps))
    return out


def _owned(session, acc, kind: str, id: uuid.UUID, cap: str):
    obj = get_or_404(session, OWNED_KINDS[kind], id)
    caps = acc.owned(kind, obj)
    need(caps, cap, kind)
    return with_access(obj, caps)


def _done(acc, kind: str, obj):
    return with_access(obj, acc.owned(kind, obj))


# --- credentials -----------------------------------------------------------------


def _environment(cred: m.Credential, entries: list[s.EnvironmentEntryIn], stored: dict[str, str]) -> dict[str, str]:
    """An environment credential's entries: their names (and whether each is a file) on the credential, the
    values returned for the secret. An entry without a value keeps the stored one of its name."""
    if cred.kind != "environment":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "environment: only for environment credentials")
    values: dict[str, str] = {}
    for e in entries:
        if e.name in values:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"environment: {e.name} is there twice")
        value = e.value if e.value is not None else stored.get(e.name)
        if value is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"environment: {e.name} needs a value")
        values[e.name] = value
    cred.environment = [{"name": e.name, "file": e.file} for e in entries]
    return values


# A container registry: https and a host (podman logs in to the host; the scheme is for people).
REGISTRY_URL_RE = re.compile(r"^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?$")


CHECKMK_URL_RE = re.compile(r"^https?://[^/\s?#@]+(/[^/\s?#@]+)*/[A-Za-z0-9_-]+$")


def _needs_passphrase(private_key: str) -> bool:
    """Whether an SSH key has a passphrase. False for one that can't be read here: ssh may know its format."""
    data = private_key.encode()
    load = serialization.load_ssh_private_key if b"OPENSSH" in data else serialization.load_pem_private_key
    try:
        load(data, password=None)
    except TypeError:  # encrypted, and no password given
        return True
    except ValueError, UnsupportedAlgorithm:
        pass
    return False


def _check_machine(cred: m.Credential, secrets: dict, refuse: Callable[[str], NoReturn]) -> None:
    """A machine credential's platform, username and connection settings."""
    cred.platform = cred.platform or "unix"
    settings = cred.connection = {k: v for k, v in (cred.connection or {}).items() if v is not None}
    if cred.platform == "unix":
        if not cred.username:
            refuse("username: required for machine credentials")
        if not s.NAME_RE.match(cred.username):
            refuse("username: letters, digits, '.', '_' and '-' for Unix machine credentials")
        if others := sorted(settings.keys() - {"port"}):
            refuse(f"connection: {', '.join(others)}: only for Windows")
        return
    certificate = secrets.get("client_certificate")
    if not cred.username and not certificate:
        refuse("username: required, unless the login is a client certificate")
    if cred.username and not s.WINDOWS_USER_RE.match(cred.username):
        refuse("username: user, DOMAIN\\user or user@DOMAIN")
    if cred.certificates:
        cred.certificates = _pem_certificates(cred.certificates, "certificates")
    if certificate:
        if "-----BEGIN CERTIFICATE-----" not in certificate or "PRIVATE KEY-----" not in certificate:
            refuse("client_certificate: PEM with the certificate and its private key")
        if "ENCRYPTED" in certificate:
            refuse("client_certificate: its private key must not have a passphrase")
    auth, ssh = settings.get("auth"), settings.get("type") == "ssh"
    if ssh and not (secrets.get("ssh_private_key") or secrets.get("password")):
        refuse("SSH needs ssh_private_key or password")
    if not ssh and auth == "certificate" and not certificate:
        refuse("client_certificate: required for certificate logins")
    if not ssh and auth == "kerberos" and "@" not in cred.username:
        refuse("username: user@domain for Kerberos logins, with the domain's DNS name")
    if not ssh and auth not in (None, "certificate") and not secrets.get("password"):
        refuse(f"password: required for {auth} logins")
    if auth == "certificate" and settings.get("protocol") == "http":
        refuse("connection: certificate logins need HTTPS")


ASKED = "(asked at launch)"  # a secret asked at launch, while _store_secrets checks the others


def _store_secrets(cred: m.Credential, key: bytes, secrets: dict) -> None:
    """Checks the credential's fields for its kind, then stores the secrets encrypted. Those asked at launch count as
    set for the checks, and aren't stored."""
    secrets = {k: v for k, v in secrets.items() if v}
    asked = set(cred.ask_at_launch or ())
    if asked and cred.kind != "ssh":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "ask_at_launch: only for machine credentials")
    if both := sorted(asked & set(secrets)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{', '.join(both)}: asked at launch, so not stored here"
        )
    secrets |= dict.fromkeys(asked, ASKED)

    def refuse(detail: str) -> NoReturn:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)

    if cred.url is not None and cred.kind not in (
        "proxy",
        "galaxy",
        "netbox",
        "foreman",
        "checkmk",
        "smtp",
        "entra",
        "registry",
    ):
        refuse("url: only for proxy, Galaxy, NetBox, Foreman, Checkmk, SMTP, Entra app and registry credentials")
    if cred.url is not None and (cred.kind == "smtp") != cred.url.startswith("smtp"):
        refuse("url: smtps://, smtp:// or smtp+insecure:// for SMTP credentials, http(s):// for the others")
    if cred.auth_url is not None and cred.kind != "galaxy":
        refuse("auth_url: only for Galaxy credentials")
    windows = cred.kind == "ssh" and cred.platform == "windows"
    if cred.certificates is not None and cred.kind not in ("ca", "smtp") and not windows:
        refuse("certificates: only for CA, SMTP and Windows machine credentials")
    if cred.kind != "ssh" and (cred.platform is not None or cred.connection is not None):
        refuse("platform, connection: only for machine credentials")
    if "client_certificate" in secrets and not windows:
        refuse("client_certificate: only for Windows machine credentials")
    if cred.kind == "ca":
        if secrets or cred.username:
            refuse("CA credentials have certificates, nothing else")
        cred.certificates = _pem_certificates(cred.certificates or "", "certificates")
        if cred.certificates is None:
            refuse("certificates: required for CA credentials")
    elif cred.kind == "galaxy":
        if not cred.url:
            refuse("url: required for Galaxy credentials")
        if set(secrets) - {"password"} or cred.username:
            refuse("Galaxy credentials have a URL and optionally a token (password) and an auth URL, nothing else")
    elif cred.kind == "netbox":
        if not cred.url:
            refuse("url: required for NetBox credentials")
        if set(secrets) != {"password"} or cred.username:
            refuse("NetBox credentials have a URL and a token (password), nothing else")
    elif cred.kind in ("foreman", "checkmk"):
        what = "Foreman / Red Hat Satellite" if cred.kind == "foreman" else "Checkmk"
        if not cred.url:
            refuse(f"url: required for {what} credentials")
        cred.url = cred.url.rstrip("/")
        if cred.kind == "checkmk" and not CHECKMK_URL_RE.match(cred.url):
            refuse("url: the Checkmk server and site, such as https://checkmk.example.com/mysite")
        if not cred.username or set(secrets) != {"password"}:
            refuse(f"{what} credentials have a URL, a username and a password (or secret), nothing else")
    elif cred.kind == "aws":
        if not cred.username or set(secrets) != {"password"}:
            refuse("AWS credentials have an access key ID (username) and a secret access key (password), nothing else")
    elif cred.kind == "smtp":
        if not cred.url or not notifications.check_smtp_url(cred.url):
            refuse(
                "url: an SMTP server such as smtps://mail.example.com, smtp://mail.example.com:587 (STARTTLS) "
                "or smtp+insecure://relay:25 (no TLS)"
            )
        if set(secrets) - {"password"} or bool(cred.username) != bool(secrets):
            refuse("SMTP credentials have a URL and optionally a username with a password, nothing else")
        if cred.certificates:
            cred.certificates = _pem_certificates(cred.certificates, "certificates")
    elif cred.kind == "entra":
        if not cred.url or not teams.ENTRA_AUTHORITY_RE.match(cred.url):
            refuse("url: the tenant's authority, https://login.microsoftonline.com/<tenant ID or domain>")
        if not teams.GUID_RE.match(cred.username or ""):
            refuse("username: the app's client (application) ID")
        if set(secrets) != {"password"}:
            refuse(
                "Entra app credentials have a tenant (url), a client ID (username) and a client secret (password), "
                "nothing else"
            )
    elif cred.kind == "environment":
        if not cred.environment:
            refuse("environment: at least one entry")
        if set(secrets) != {"environment"} or cred.username:
            refuse("environment credentials have their entries, nothing else")
    elif cred.kind == "registry":
        if not cred.url or not REGISTRY_URL_RE.match(cred.url):
            refuse("url: the registry as https://<host>[:port], such as https://quay.io")
        cred.url = cred.url.rstrip("/")
        if not cred.username or set(secrets) != {"password"}:
            refuse("registry credentials have a URL, a username and a password (or token), nothing else")
    elif cred.kind == "vault":
        if cred.username and not s.NAME_RE.match(cred.username):
            refuse("username: a vault ID is letters, digits, '.', '_' and '-' (or empty: the default ID)")
        if set(secrets) != {"password"}:
            refuse("vault credentials have a vault password and optionally a vault ID (username), nothing else")
    elif cred.kind == "proxy":
        if not cred.url:
            refuse("url: required for proxy credentials")
        if not s.PROXY_URL_RE.match(cred.url):
            refuse("url: a proxy URL is http:// or https://, a host and a port, without a login")
        if set(secrets) - {"password"} or bool(cred.username) != bool(secrets):
            refuse("proxy credentials have a URL and optionally a username with a password, nothing else")
    elif not (secrets.get("ssh_private_key") or secrets.get("password") or secrets.get("client_certificate")):
        refuse("needs ssh_private_key or password" + (" or client_certificate" if windows else ""))
    if "ssh_private_key" in secrets and "PRIVATE KEY" not in secrets["ssh_private_key"]:
        refuse("ssh_private_key is not a private key")
    if cred.kind == "ssh":
        _check_machine(cred, secrets, refuse)
    elif cred.kind == "scm" and "become_password" in secrets:
        refuse("become_password: only for machine credentials")
    if cred.kind in ("ssh", "scm") and "ssh_key_passphrase" in secrets and "ssh_private_key" not in secrets:
        refuse("ssh_key_passphrase: needs ssh_private_key")
    if "ssh_private_key" in secrets and "ssh_key_passphrase" not in secrets:
        if _needs_passphrase(secrets["ssh_private_key"]):
            refuse("ssh_key_passphrase: the SSH key has a passphrase, enter it too")
    secrets = {k: v for k, v in secrets.items() if k not in asked}
    cred.secret = crypto.encrypt(key, cred.id, secrets)
    cred.has_ssh_private_key = "ssh_private_key" in secrets
    cred.has_password = "password" in secrets
    cred.has_become_password = "become_password" in secrets
    cred.has_ssh_key_passphrase = "ssh_key_passphrase" in secrets
    cred.has_client_certificate = "client_certificate" in secrets


@admin.get("/credentials", response_model=list[s.CredentialOut])
def list_credentials(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    """With use_count: how many places each is set (the list's Usage chart; unused ones can be deleted)."""
    creds = _list_owned(session, acc, "credential", organization, team)
    counts = _credential_use_counts(session, [c.id for c in creds])
    for c in creds:
        c.use_count = counts.get(c.id, 0)
    return creds


def _credential_use_counts(session, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """How many places each credential is set, as credential_usage counts them (all, seen or not)."""
    counts: dict[uuid.UUID, int] = {}
    if not ids:
        return counts
    columns = [
        m.Team.default_credential_id,
        m.Organization.default_credential_id,
        m.Project.credential_id,
        m.Project.proxy_credential_id,
        m.Project.ca_credential_id,
        m.Template.credential_id,
        m.InventorySource.proxy_credential_id,
        m.InventorySource.ca_credential_id,
        m.InventorySource.credential_id,
        m.InventorySource.all_credential_id,
        m.Host.credential_id,
        m.Group.credential_id,
        m.HostSource.credential_id,
        m.GroupSource.credential_id,
        m.ExecutionEnvironment.registry_credential_id,
        m.Notifier.credential_id,
        m.template_vault_credentials.c.credential_id,
        m.template_application_credentials.c.credential_id,
        m.inventory_source_credentials.c.credential_id,
        m.inventory_source_vault_credentials.c.credential_id,
        m.team_vault_credentials.c.credential_id,
        m.organization_vault_credentials.c.credential_id,
    ]
    for col in columns:
        for cid, n in session.execute(select(col, func.count()).where(col.in_(ids)).group_by(col)):
            counts[cid] = counts.get(cid, 0) + n
    wanted = {str(i): i for i in ids}
    for galaxy in session.scalars(select(m.Organization.galaxy_credential_ids)):
        for x in galaxy or []:
            if str(x) in wanted:
                counts[wanted[str(x)]] = counts.get(wanted[str(x)], 0) + 1
    return counts


def _server(url: str | None) -> tuple[str, str] | None:
    return (u.scheme, u.netloc.lower()) if url and (u := urlsplit(url)) else None


def _servers(cred: m.Credential) -> tuple:
    return _server(cred.url), _server(cred.auth_url)


def _keep_server(old: tuple, new: tuple, stored: dict[str, Any], given: Set[str]) -> None:
    """Stored secrets stay with the servers they were entered for: a new one (scheme, host or port) needs all of
    them again. Who may change a credential must not learn its secret by sending it elsewhere."""
    moved = any(n is not None and n != o for o, n in zip(old, new, strict=True))
    if moved and {f for f in crypto.SECRET_FIELDS if stored.get(f)} - given:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "the server changed: enter the credential's secrets again"
        )


@admin.post("/credentials", response_model=s.CredentialOut, status_code=201)
def create_credential(body: s.CredentialIn, session: SessionDep, request: Request, acc: AccessDep):
    cred = m.Credential(
        id=uuid.uuid4(),
        name=body.name,
        kind=body.kind,
        username=body.username,
        url=body.url,
        auth_url=body.auth_url,
        certificates=body.certificates,
        platform=body.platform,
        connection=body.connection.model_dump(exclude_none=True) if body.connection else None,
        ask_at_launch=sorted(set(body.ask_at_launch)),
        **_owner(session, acc, body),
    )
    key = request.app.state.settings.secret_key
    secrets: dict[str, Any] = {f: getattr(body, f) for f in crypto.SECRET_FIELDS}
    if body.environment is not None:
        secrets["environment"] = _environment(cred, body.environment, {})
    _store_secrets(cred, key, secrets)
    session.add(cred)
    commit(session)
    return _done(acc, "credential", cred)


# --- copies: the original's settings under a new name, with the same owner ---------------------------------------


def _copy_body(obj, schema: type[s.In], **given):
    """The create body of a copy: the original's values of the schema's fields, then given."""
    fields = {f: getattr(obj, f) for f in schema.model_fields if hasattr(obj, f)}
    return schema.model_validate({**fields, **given})


@admin.post("/credentials/{id}/copy", response_model=s.CredentialOut, status_code=201)
def copy_credential(id: uuid.UUID, body: s.ObjectCopyIn, session: SessionDep, request: Request, acc: AccessDep):
    """A new credential with the original's fields and stored secrets, encrypted again for the copy. Needs edit on
    it, as its secrets go along, and edit on its owner."""
    source = _owned(session, acc, "credential", id, EDIT)
    owner = _owner(session, acc, s.OwnerIn(organization_id=source.organization_id, team_id=source.team_id))
    key = request.app.state.settings.secret_key
    try:
        stored = crypto.decrypt(key, source.id, source.secret)
    except crypto.DecryptError:
        raise HTTPException(status.HTTP_409_CONFLICT, f"the original's stored secrets {crypto.UNREADABLE}") from None
    columns = {
        c.key: getattr(source, c.key)
        for c in m.Credential.__table__.columns
        if c.key not in ("id", "name", "secret", "created_at", "updated_at", "organization_id", "team_id")
    }
    cred = m.Credential(**columns, id=uuid.uuid4(), name=body.name, **owner)
    cred.secret = crypto.encrypt(key, cred.id, stored)
    session.add(cred)
    commit(session)
    return _done(acc, "credential", cred)


@admin.get("/credentials/{id}", response_model=s.CredentialOut)
def get_credential(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _owned(session, acc, "credential", id, VIEW)


@admin.patch("/credentials/{id}", response_model=s.CredentialOut)
def update_credential(id: uuid.UUID, body: s.CredentialPatch, session: SessionDep, request: Request, acc: AccessDep):
    """Needs edit ("manage"); use only lets the credential be attached."""
    cred = _owned(session, acc, "credential", id, EDIT)
    _move_owner(session, acc, cred, body)
    _no_nulls(body, "username")
    _no_nulls(body, "environment")
    _no_nulls(body, "ask_at_launch")
    servers = _servers(cred)
    apply(cred, body, skip=(*crypto.SECRET_FIELDS, "team_id", "environment", "connection", "ask_at_launch"))
    if "connection" in body.model_fields_set:
        cred.connection = body.connection.model_dump(exclude_none=True) if body.connection else None
    if body.ask_at_launch is not None:
        cred.ask_at_launch = sorted(set(body.ask_at_launch))
    changed = body.model_fields_set & set(crypto.SECRET_FIELDS)
    if changed or body.model_fields_set & {
        "ask_at_launch",
        "username",
        "url",
        "auth_url",
        "certificates",
        "environment",
        "platform",
        "connection",
    }:
        key = request.app.state.settings.secret_key
        try:
            secrets: dict[str, Any] = dict(crypto.decrypt(key, cred.id, cred.secret))
        except crypto.DecryptError:
            if not changed and body.environment is None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT, f"its stored secrets {crypto.UNREADABLE}: set them again"
                ) from None
            secrets = {}  # unreadable: what's given now replaces them
        _keep_server(servers, _servers(cred), secrets, changed)
        for field in changed:
            secrets[field] = getattr(body, field)  # None clears it
        for field in set(cred.ask_at_launch) - changed:  # asked from now on: the stored one goes
            secrets.pop(field, None)
        if body.environment is not None:
            secrets["environment"] = _environment(cred, body.environment, secrets.get("environment", {}))
        _store_secrets(cred, key, secrets)
    commit(session)
    return _done(acc, "credential", cred)


@admin.delete("/credentials/{id}", status_code=204)
def delete_credential(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return delete(session, _owned(session, acc, "credential", id, EDIT))


@admin.get("/credentials/{id}/usage", response_model=s.CredentialUsage)
def credential_usage(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Where the credential is set, as what: the places the user sees, and how many others there are. While it's
    set anywhere (but a grant), it can't be deleted."""
    cred = _owned(session, acc, "credential", id, VIEW)
    uses: list[s.CredentialUse] = []
    hidden = 0

    def add(kind: str, obj, role: str, sees: bool, inventory_id: uuid.UUID | None = None):
        nonlocal hidden
        if sees:
            uses.append(s.CredentialUse(kind=kind, id=obj.id, name=obj.name, role=role, inventory_id=inventory_id))
        else:
            hidden += 1

    def where(model, *columns):
        return session.scalars(select(model).where(or_(*[c == cred.id for c in columns])).order_by(model.name)).all()

    for o in session.scalars(select(m.Organization).where(m.Organization.id == cred.organization_id)):
        if o.default_credential_id == cred.id:
            add("organization", o, "default machine credential", acc.sees_org(o.id))
        if str(cred.id) in [str(x) for x in (o.galaxy_credential_ids or [])]:
            add("organization", o, "Galaxy server", acc.sees_org(o.id))
        if cred.id in o.default_vault_credential_ids:
            add("organization", o, "default vault credential", acc.sees_org(o.id))
    teams = {t.id: (t, "default machine credential") for t in where(m.Team, m.Team.default_credential_id)}
    for t in session.scalars(
        select(m.Team)
        .join(m.team_vault_credentials, m.team_vault_credentials.c.team_id == m.Team.id)
        .where(m.team_vault_credentials.c.credential_id == cred.id)
    ):
        teams.setdefault(t.id, (t, "default vault credential"))
    for t, role in sorted(teams.values(), key=lambda x: x[0].name):
        add("team", t, role, acc.sees_team(t.id))
    for p in where(m.Project, m.Project.credential_id, m.Project.proxy_credential_id, m.Project.ca_credential_id):
        role = (
            "source control"
            if p.credential_id == cred.id
            else "proxy"
            if p.proxy_credential_id == cred.id
            else "certificate authorities"
        )
        add("project", p, role, VIEW in acc.owned("project", p))
    templates = {t.id: (t, "machine credential") for t in where(m.Template, m.Template.credential_id)}
    for table, role in ((m.template_vault_credentials, "vault"), (m.template_application_credentials, "application")):
        for template in session.scalars(
            select(m.Template).join(table, table.c.template_id == m.Template.id).where(table.c.credential_id == cred.id)
        ):
            templates.setdefault(template.id, (template, role))
    for t, role in sorted(templates.values(), key=lambda x: x[0].name):
        add("template", t, role, VIEW in acc.template(t))
    inventories: dict[uuid.UUID, bool] = {}

    def sees_inventory(inv_id: uuid.UUID) -> bool:
        if inv_id not in inventories:
            inventories[inv_id] = VIEW in acc.owned("inventory", session.get(m.Inventory, inv_id))
        return inventories[inv_id]

    sources = {
        x.id: (
            x,
            "proxy"
            if x.proxy_credential_id == cred.id
            else "certificate authorities"
            if x.ca_credential_id == cred.id
            else "default machine credential"
            if x.credential_id == cred.id
            else "machine credential of the inventory (glodrik_credential in all)",
        )
        for x in where(
            m.InventorySource,
            m.InventorySource.proxy_credential_id,
            m.InventorySource.ca_credential_id,
            m.InventorySource.credential_id,
            m.InventorySource.all_credential_id,
        )
    }
    for table, role in (
        (m.inventory_source_credentials, "source credential"),
        (m.inventory_source_vault_credentials, "vault"),
    ):
        for x in session.scalars(
            select(m.InventorySource)
            .join(table, table.c.source_id == m.InventorySource.id)
            .where(table.c.credential_id == cred.id)
        ):
            sources.setdefault(x.id, (x, role))
    for x, role in sorted(sources.values(), key=lambda v: v[0].name):
        add("inventory_source", x, role, sees_inventory(x.inventory_id), x.inventory_id)
    for model, kind in ((m.Host, "host"), (m.Group, "group")):
        for x in where(model, model.credential_id):
            add(kind, x, "machine credential", sees_inventory(x.inventory_id), x.inventory_id)
    claims: tuple[tuple[Any, Any, Any, str], ...] = (
        (m.Host, m.HostSource, m.HostSource.host_id, "host"),
        (m.Group, m.GroupSource, m.GroupSource.group_id, "group"),
    )
    for model, claim, key, kind in claims:
        rows = session.execute(
            select(model, m.InventorySource.name)
            .join(claim, key == model.id)
            .join(m.InventorySource, m.InventorySource.id == claim.source_id)
            .where(claim.credential_id == cred.id)
            .order_by(model.name)
        ).all()
        for entry, source_name in rows:
            inv_id = entry.inventory_id
            add(kind, entry, f"machine credential from {source_name}", sees_inventory(inv_id), inv_id)
    for e in where(m.ExecutionEnvironment, m.ExecutionEnvironment.registry_credential_id):
        add("execution_environment", e, "registry login", VIEW in acc.owned("execution_environment", e))
    for n in where(m.Notifier, m.Notifier.credential_id):
        add("notifier", n, "mail server" if n.kind == "email" else "Entra app", VIEW in acc.owned("notifier", n))
    return s.CredentialUsage(uses=uses, hidden=hidden)


@admin.get("/credentials/{id}/history", response_model=s.AuditOut)
def credential_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: Literal["access"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The credential's changes and its access (topic: only that), newest first. For everyone who sees it."""
    _owned(session, acc, "credential", id, VIEW)
    return _history(session, _own_and_grants("credential", id, topic), limit, offset)


# --- gateways --------------------------------------------------------------------


def _check_gateway_chain(session, gw: m.Gateway) -> None:
    """No way through gateways leads back to gw: a gateway goes on to the one it's reached through, a group to each
    of its members."""

    def onward(g: m.Gateway) -> list[m.Gateway]:
        if g.kind == "group":
            return list(g.members)
        return [session.get(m.Gateway, g.via_id)] if g.via_id is not None else []

    seen: set[uuid.UUID] = set()
    todo = onward(gw)
    while todo:
        g = todo.pop()
        if g.id == gw.id:
            field = "member_ids" if gw.kind == "group" else "via_id"
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: the gateways lead back to {gw.name}")
        if g.id not in seen:
            seen.add(g.id)
            todo += onward(g)


def _gateway_members(session, acc, ids: list[uuid.UUID], organization_id: uuid.UUID) -> list[m.Gateway]:
    """A group's members: gateways (groups don't nest) in the organization, with use on each."""
    members = []
    for gid in dict.fromkeys(ids):
        g = use_ref(session, acc, "gateway", gid, "member_ids", organization_id)
        if g.kind == "group":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"member_ids: {g.name} is a group itself")
        members.append(g)
    return members


def _check_gateway_kind(gw: m.Gateway) -> None:
    """A gateway has an address and no members; a group members and no address, port or via."""
    if gw.kind == "gateway":
        if not gw.address or gw.port is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "address, port: a gateway needs both")
        if gw.members:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "member_ids: only a group has members")
    elif gw.address is not None or gw.port is not None or gw.via_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "a group has no address, port or via_id: its members do"
        )
    elif not gw.members:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "member_ids: a group needs at least one gateway")


@admin.get("/gateways", response_model=list[s.GatewayOut])
def list_gateways(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    return _list_owned(session, acc, "gateway", organization, team)


@admin.post("/gateways", response_model=s.GatewayOut, status_code=201)
def create_gateway(body: s.GatewayIn, session: SessionDep, acc: AccessDep):
    owner = _owner(session, acc, body)
    use_ref(session, acc, "gateway", body.via_id, "via_id", owner["organization_id"])
    fields = body.model_dump(exclude={"member_ids"})
    if body.kind == "gateway" and body.port is None:
        fields["port"] = 2222
    gw = m.Gateway(id=uuid.uuid4(), **{**fields, **owner})
    gw.members = _gateway_members(session, acc, body.member_ids, owner["organization_id"])
    _check_gateway_kind(gw)
    session.add(gw)
    _check_gateway_chain(session, gw)
    commit(session)
    return _done(acc, "gateway", gw)


@admin.post("/gateways/{id}/copy", response_model=s.GatewayOut, status_code=201)
def copy_gateway(id: uuid.UUID, body: s.ObjectCopyIn, session: SessionDep, acc: AccessDep):
    """A new gateway, or group with the same members, of the same owner. Needs view on it and what creating the copy
    needs."""
    gw = _owned(session, acc, "gateway", id, VIEW)
    return create_gateway(_copy_body(gw, s.GatewayIn, name=body.name), session, acc)


@admin.get("/gateways/{id}", response_model=s.GatewayOut)
def get_gateway(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _owned(session, acc, "gateway", id, VIEW)


@admin.patch("/gateways/{id}", response_model=s.GatewayOut)
def update_gateway(id: uuid.UUID, body: s.GatewayPatch, session: SessionDep, acc: AccessDep):
    gw = _owned(session, acc, "gateway", id, EDIT)
    if "via_id" in body.model_fields_set:
        use_ref(session, acc, "gateway", body.via_id, "via_id", gw.organization_id, current=gw.via_id)
    if body.member_ids is not None:
        kept = {g.id: g for g in gw.members}
        new = [i for i in body.member_ids if i not in kept]
        added = {g.id: g for g in _gateway_members(session, acc, new, gw.organization_id)}
        gw.members = [kept.get(i) or added[i] for i in dict.fromkeys(body.member_ids)]
    _move_owner(session, acc, gw, body)
    apply(gw, body, skip=("team_id", "member_ids"))
    _check_gateway_kind(gw)
    _check_gateway_chain(session, gw)
    commit(session)
    return _done(acc, "gateway", gw)


@admin.delete("/gateways/{id}", status_code=204)
def delete_gateway(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return delete(
        session,
        _owned(session, acc, "gateway", id, EDIT),
        "hosts, groups, inventories, inventory sources or other gateways connect through it, or it's in a gateway"
        " group",
    )


# --- inventories, hosts, groups ------------------------------------------------------


def _counted(session, invs: list[m.Inventory]) -> list[m.Inventory]:
    """Sets host_count, group_count, manual_host_count, disabled_host_count and sources (with when their latest sync
    started) on each inventory."""
    ids = [i.id for i in invs]
    hosts: dict[uuid.UUID, int] = {}
    manual: dict[uuid.UUID, int] = {}
    disabled: dict[uuid.UUID, int] = {}
    groups: dict[uuid.UUID, int] = {}
    sources: dict[uuid.UUID, list[m.InventorySource]] = {}
    started: dict[uuid.UUID, datetime] = {}
    if ids:
        hosts = dict(
            session.execute(
                select(m.Host.inventory_id, func.count())
                .where(m.Host.inventory_id.in_(ids))
                .group_by(m.Host.inventory_id)
            ).all()
        )
        manual = dict(
            session.execute(
                select(m.Host.inventory_id, func.count())
                .where(m.Host.inventory_id.in_(ids), m.Host.manual)
                .group_by(m.Host.inventory_id)
            ).all()
        )
        disabled = dict(
            session.execute(
                select(m.Host.inventory_id, func.count())
                .where(m.Host.inventory_id.in_(ids), ~inventories.active_hosts())
                .group_by(m.Host.inventory_id)
            ).all()
        )
        groups = dict(
            session.execute(
                select(m.Group.inventory_id, func.count())
                .where(m.Group.inventory_id.in_(ids))
                .group_by(m.Group.inventory_id)
            ).all()
        )
        for src in session.scalars(
            select(m.InventorySource)
            .where(m.InventorySource.inventory_id.in_(ids))
            .order_by(m.InventorySource.position, m.InventorySource.name)
        ):
            sources.setdefault(src.inventory_id, []).append(src)
        jobs = [x.sync_job_id for xs in sources.values() for x in xs if x.sync_job_id]
        if jobs:
            started = {
                j: st or created
                for j, st, created in session.execute(
                    select(m.Job.id, m.Job.started_at, m.Job.created_at).where(m.Job.id.in_(jobs))
                )
            }
    for i in invs:
        i.host_count, i.group_count = hosts.get(i.id, 0), groups.get(i.id, 0)
        i.manual_host_count, i.disabled_host_count = manual.get(i.id, 0), disabled.get(i.id, 0)
        i.sources = [
            s.SourceSummary(
                id=x.id,
                name=x.name,
                sync_status=x.sync_status,
                sync_error=x.sync_error,
                sync_job_id=x.sync_job_id,
                synced_at=x.synced_at,
                sync_started_at=started.get(x.sync_job_id) if x.sync_job_id else None,
            )
            for x in sources.get(i.id, [])
        ]
    return invs


@admin.get("/variables/reserved", response_model=s.ReservedVarsOut)
def reserved_variables(_: AccessDep, of: s.VarsOf = "job"):
    """The variables Glodrik sets itself (connections through credentials and gateways), which a job (templates,
    launches), an inventory and its groups, or a host can't set, except with their allowed values; the UI flags them
    while they're typed."""
    names = set(s.reserved_names(of)) | (set() if of == "job" else set(s.SOURCED_CONNECTION_VARS))
    return s.ReservedVarsOut(names=sorted(names), allowed=s.allowed_values(of))


@admin.get("/inventories", response_model=list[s.InventoryOut])
def list_inventories(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    """With each inventory's number of hosts and groups."""
    return _counted(session, _list_owned(session, acc, "inventory", organization, team))


@admin.get("/inventories/sync-activity", response_model=list[s.DayFigures])
def inventories_sync_activity(
    session: SessionDep,
    acc: AccessDep,
    start: datetime,
    end: datetime,
    tz: str = "UTC",
    organization: uuid.UUID | None = None,
    team: uuid.UUID | None = None,
    by_inventory: bool = False,
):
    """The inventories list's source sync activity: as for projects, the syncs of the sources of the
    inventories the user can see."""
    ids = [i.id for i in _list_owned(session, acc, "inventory", organization, team)]
    return _sync_activity(
        session,
        m.Job.kind == "inventory_sync",
        m.Job.inventory_id.in_(ids),
        start=start,
        end=end,
        tz=tz,
        by=m.Job.inventory_id if by_inventory else None,
    )


@admin.post("/inventories", response_model=s.InventoryOut, status_code=201)
def create_inventory(body: s.InventoryIn, session: SessionDep, acc: AccessDep):
    owner = _owner(session, acc, body)
    use_ref(session, acc, "gateway", body.gateway_id, "gateway_id", owner["organization_id"])
    _zone_ref(session, body.zone_id)
    inv = m.Inventory(**{**body.model_dump(), **owner})
    session.add(inv)
    commit(session)
    return _done(acc, "inventory", inv)


@admin.get("/inventories/{id}", response_model=s.InventoryOut)
def get_inventory(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    inv = _counted(session, [_owned(session, acc, "inventory", id, VIEW)])[0]
    inv.vars_in_effect = inventories.inventory_vars(session, inv.id)
    conn = inventories.inventory_connection(session, inv.id)
    inv.sourced_credential = _sourced(session, conn, "credential")
    inv.sourced_gateway = _sourced(session, conn, "gateway")
    inv.sourced_zone = _sourced(session, conn, "zone")
    inv.source_vars = [
        s.SourceVars(id=x.id, name=x.name, position=n, vars=x.all_vars)
        for n, x in enumerate(inventories.ordered_sources(session, inv.id), start=1)
        if x.all_vars
    ]
    return inv


@admin.patch("/inventories/{id}", response_model=s.InventoryOut)
def update_inventory(id: uuid.UUID, body: s.InventoryPatch, session: SessionDep, acc: AccessDep):
    inv = _owned(session, acc, "inventory", id, EDIT)
    if "gateway_id" in body.model_fields_set:
        use_ref(session, acc, "gateway", body.gateway_id, "gateway_id", inv.organization_id, current=inv.gateway_id)
    if "zone_id" in body.model_fields_set:
        _zone_ref(session, body.zone_id)
    _move_owner(session, acc, inv, body)
    apply(inv, body, skip=("team_id",))
    commit(session)
    return _done(acc, "inventory", inv)


@admin.delete("/inventories/{id}", status_code=204)
def delete_inventory(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return delete(session, _owned(session, acc, "inventory", id, EDIT))


# A source's state that belongs to its own syncs: a copy's source starts without them.
_SOURCE_SYNC_STATE = ("sync_job_id", "sync_status", "sync_error", "sync_again")


def _copy_rows(session, table, where, ids: dict[str, dict]) -> int:
    """Inserts the rows of table that match where again, each column of ids mapped from old to new values."""
    rows = [dict(r._mapping) for r in session.execute(select(table).where(where))]
    for row in rows:
        for column, mapping in ids.items():
            row[column] = mapping[row[column]]
    if rows:
        session.execute(table.insert(), rows)
    return len(rows)


@admin.post("/inventories/{id}/copy", response_model=s.InventoryOut, status_code=201)
def copy_inventory(id: uuid.UUID, body: s.ObjectCopyIn, session: SessionDep, acc: AccessDep):
    """A new inventory with the same owner and everything it holds: its variables and gateway, its hosts and
    groups as they are (with what each source brought, and the credentials and gateways set on them), and its
    sources' settings with what they last synced. Grants, schedules and notifications stay the original's.
    Needs view on it, edit on the owner and use on every project, credential, gateway and execution
    environment the copy refers to. The hosts and groups aren't recorded one by one in the audit log, as
    with a sync."""
    old = _owned(session, acc, "inventory", id, VIEW)
    org = old.organization_id
    owner = _owner(session, acc, s.OwnerIn(organization_id=org, team_id=old.team_id))
    Inv = m.Inventory
    taken = select(Inv.id).where(
        Inv.organization_id == org, Inv.team_id.is_not_distinct_from(old.team_id), Inv.name == body.name
    )
    if session.scalar(taken) is not None:  # before the flush below, which would fail on it
        raise HTTPException(status.HTTP_409_CONFLICT, "name already exists")
    hosts = list(session.scalars(select(m.Host).where(m.Host.inventory_id == id)))
    groups = list(session.scalars(select(m.Group).where(m.Group.inventory_id == id)))
    sources = inventories.ordered_sources(session, id)
    refs: list[tuple[str, uuid.UUID | None, str]] = [("gateway", old.gateway_id, "gateway_id")]
    entries: list[m.Host | m.Group] = [*hosts, *groups]
    for x in entries:
        refs += [("credential", x.credential_id, "credential_id"), ("gateway", x.gateway_id, "gateway_id")]
    for src in sources:
        refs += [
            ("project", src.project_id, "project_id"),
            ("execution_environment", src.execution_environment_id, "execution_environment_id"),
            ("credential", src.proxy_credential_id, "proxy_credential_id"),
            ("credential", src.ca_credential_id, "ca_credential_id"),
            ("credential", src.credential_id, "credential_id"),
            ("gateway", src.gateway_id, "gateway_id"),
            ("credential", src.all_credential_id, "credential_id"),
            ("gateway", src.all_gateway_id, "gateway_id"),
            *(("credential", c.id, "credential_ids") for c in (*src.credentials, *src.vault_credentials)),
        ]
    claimed = [
        *session.execute(
            select(m.HostSource.credential_id, m.HostSource.gateway_id).where(
                m.HostSource.host_id.in_([x.id for x in hosts])
            )
        ),
        *session.execute(
            select(m.GroupSource.credential_id, m.GroupSource.gateway_id).where(
                m.GroupSource.group_id.in_([x.id for x in groups])
            )
        ),
    ]
    for cred_id, gw_id in claimed:
        refs += [("credential", cred_id, "credential_id"), ("gateway", gw_id, "gateway_id")]
    with session.no_autoflush:
        for kind, ref_id, field in dict.fromkeys(refs):
            use_ref(session, acc, kind, ref_id, field, org)

    inv = m.Inventory(
        id=uuid.uuid4(),
        name=body.name,
        description=old.description,
        vars=old.vars,
        gateway_id=old.gateway_id,
        zone_id=old.zone_id,
        **owner,
    )
    session.add(inv)
    source_ids: dict = {}
    for src in sources:
        copied = {
            c.key: getattr(src, c.key)
            for c in m.InventorySource.__table__.columns
            if c.key not in ("id", "inventory_id", "created_at", *_SOURCE_SYNC_STATE)
        }
        new = m.InventorySource(**copied, id=uuid.uuid4(), inventory_id=inv.id)
        new.credentials, new.vault_credentials = list(src.credentials), list(src.vault_credentials)
        session.add(new)
        source_ids[src.id] = new.id
    session.flush()

    host_ids = {x.id: uuid.uuid4() for x in hosts}
    group_ids = {x.id: uuid.uuid4() for x in groups}
    inventory_ids = {id: inv.id}
    _copy_rows(session, m.Host.__table__, m.Host.inventory_id == id, {"id": host_ids, "inventory_id": inventory_ids})
    # Host request tokens are the hosts' own: the copies get theirs when shown or handed by a job.
    session.execute(update(m.Host).where(m.Host.id.in_(list(host_ids.values()))).values(request_token=None))
    _copy_rows(session, m.Group.__table__, m.Group.inventory_id == id, {"id": group_ids, "inventory_id": inventory_ids})
    in_hosts, in_groups = list(host_ids), list(group_ids)
    _copy_rows(
        session,
        m.HostSource.__table__,
        m.HostSource.host_id.in_(in_hosts),
        {"host_id": host_ids, "source_id": source_ids},
    )
    _copy_rows(
        session,
        m.GroupSource.__table__,
        m.GroupSource.group_id.in_(in_groups),
        {"group_id": group_ids, "source_id": source_ids},
    )
    for table, ids in (
        (m.group_hosts, {"group_id": group_ids, "host_id": host_ids}),
        (m.group_children, {"parent_id": group_ids, "child_id": group_ids}),
        (m.group_host_sources, {"group_id": group_ids, "host_id": host_ids, "source_id": source_ids}),
        (m.group_child_sources, {"parent_id": group_ids, "child_id": group_ids, "source_id": source_ids}),
    ):
        first = next(iter(ids))
        _copy_rows(session, table, table.c[first].in_(in_groups), ids)
    audit.record(
        session,
        "inventory.copied",
        "inventory",
        inv.id,
        inv.name,
        {"from": old.name, "hosts": len(hosts), "groups": len(groups), "sources": len(sources)},
        organization_id=org,
        team_id=inv.team_id,
    )
    commit(session)
    return get_inventory(inv.id, session, acc)


def _in_inventory(session, acc, model: type[T], inv_id: uuid.UUID, id: uuid.UUID, cap: str) -> T:
    """A host or group of the inventory; it counts as the inventory."""
    _owned(session, acc, "inventory", inv_id, cap)
    obj = session.get(model, id)
    if obj is None or obj.inventory_id != inv_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__tablename__[:-1]} not found")
    return obj


def _check_refs(session, acc, inv: m.Inventory, body, current=None) -> None:
    """A host's or group's credential and gateway: in the inventory's organization, with use on them; its zone: one
    that exists."""
    if "zone_id" in body.model_fields_set:
        _zone_ref(session, body.zone_id)
    if "credential_id" in body.model_fields_set or isinstance(body, s.In):
        cred = use_ref(
            session,
            acc,
            "credential",
            body.credential_id,
            "credential_id",
            inv.organization_id,
            current=current.credential_id if current else None,
        )
        if cred is not None and cred.kind != "ssh":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "credential_id: not a machine credential")
    if "gateway_id" in body.model_fields_set or isinstance(body, s.In):
        use_ref(
            session,
            acc,
            "gateway",
            body.gateway_id,
            "gateway_id",
            inv.organization_id,
            current=current.gateway_id if current else None,
        )


def _zone_ref(session, zone_id: uuid.UUID | None) -> None:
    """Zones are global: any inventory, source or Library remote source may be set to any of them."""
    if zone_id is not None and session.get(m.Zone, zone_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "zone_id: no such zone")


def _source_refs(session, ids: list[uuid.UUID]) -> list[s.SourceRef]:
    names = (
        dict(
            session.execute(
                select(m.InventorySource.id, m.InventorySource.name).where(m.InventorySource.id.in_(ids))
            ).all()
        )
        if ids
        else {}
    )
    return [s.SourceRef(id=i, name=names[i]) for i in ids if i in names]


def _sourced(session, c: inventories.Connection, kind: str) -> s.SourcedRef | None:
    """The credential, gateway or zone a source sets on a host, group or inventory, with that source."""
    src_id = getattr(c, f"{kind}_source")
    if src_id is None:
        return None
    return s.SourcedRef(id=getattr(c, f"{kind}_id"), source=_source_refs(session, [src_id])[0])


def _hosts_out(session, hosts: list[m.Host]) -> list[s.HostOut]:
    """As in effect, from every layer (inventories.effective_hosts, host_connections)."""
    eff = inventories.effective_hosts(session, hosts)
    conns = inventories.host_connections(session, hosts)
    return [
        s.HostOut(
            id=h.id,
            name=h.name,
            address=eff[h.id].address,
            port=eff[h.id].port,
            vars=eff[h.id].vars,
            credential_id=h.credential_id,
            gateway_id=h.gateway_id,
            zone_id=h.zone_id,
            sourced_credential=_sourced(session, conns[h.id], "credential"),
            sourced_gateway=_sourced(session, conns[h.id], "gateway"),
            sourced_zone=_sourced(session, conns[h.id], "zone"),
            manual=h.manual,
            sources=_source_refs(session, eff[h.id].sources),
            enabled=h.enabled,
            disabled_by=_source_refs(session, eff[h.id].disabled_by),
            host_request_token=h.request_token is not None,
        )
        for h in hosts
    ]


SOURCED_ONLY = "comes from an inventory source: only credential_id, gateway_id, zone_id and enabled can change"


@admin.get("/inventories/{inv_id}/hosts", response_model=list[s.HostOut])
def list_hosts(inv_id: uuid.UUID, session: SessionDep, acc: AccessDep):
    _owned(session, acc, "inventory", inv_id, VIEW)
    return _hosts_out(
        session, list(session.scalars(select(m.Host).where(m.Host.inventory_id == inv_id).order_by(m.Host.name)))
    )


@admin.get("/inventories/{inv_id}/host-results", response_model=list[s.HostResult])
def host_results(inv_id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Each host's latest result on the inventory, from the newest job with results for it that the user can see
    (the Hosts tab's Last result). Hosts without any aren't listed. By host name, as jobs record them."""
    _owned(session, acc, "inventory", inv_id, VIEW)
    S, J = m.JobHostSummary, m.Job
    rows = session.execute(
        select(S.host, S.failed, S.unreachable, S.changed, J.id, J.number, J.created_at)
        .join(J, J.id == S.job_id)
        .where(J.inventory_id == inv_id, acc.job_condition())
        .ext(distinct_on(S.host))
        .order_by(S.host, J.created_at.desc())
    )
    return [
        s.HostResult(
            host=h,
            result="failed" if f else "unreachable" if u else "changed" if c else "ok",
            job_id=jid,
            job_number=n,
            at=at,
        )
        for h, f, u, c, jid, n, at in rows
    ]


@admin.post("/inventories/{inv_id}/hosts", response_model=s.HostOut, status_code=201)
def create_host(inv_id: uuid.UUID, body: s.HostIn, session: SessionDep, acc: AccessDep):
    inv = _owned(session, acc, "inventory", inv_id, EDIT)
    _check_refs(session, acc, inv, body)
    host = m.Host(inventory_id=inv_id, **body.model_dump())
    session.add(host)
    commit(session)
    return _hosts_out(session, [host])[0]


@admin.get("/inventories/{inv_id}/hosts/{id}", response_model=s.HostOut)
def get_host(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _hosts_out(session, [_in_inventory(session, acc, m.Host, inv_id, id, VIEW)])[0]


@admin.patch("/inventories/{inv_id}/hosts/{id}", response_model=s.HostOut)
def update_host(inv_id: uuid.UUID, id: uuid.UUID, body: s.HostPatch, session: SessionDep, acc: AccessDep):
    host = _in_inventory(session, acc, m.Host, inv_id, id, EDIT)
    if host.claims and body.model_fields_set - {"credential_id", "gateway_id", "zone_id", "enabled"}:
        raise HTTPException(status.HTTP_409_CONFLICT, SOURCED_ONLY)
    if "enabled" in body.model_fields_set and body.enabled is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "enabled: true or false")
    _check_refs(session, acc, host.inventory, body, current=host)
    apply(host, body)
    commit(session)
    return _hosts_out(session, [host])[0]


@admin.post("/inventories/{inv_id}/hosts/enabled", response_model=list[s.HostOut])
def set_hosts_enabled(inv_id: uuid.UUID, body: s.HostsEnabledIn, session: SessionDep, acc: AccessDep):
    """Switches the hosts on or off by hand, sourced ones too; a source's enabled variable still disables a
    host it reports off."""
    _owned(session, acc, "inventory", inv_id, EDIT)
    hosts = list(
        session.scalars(
            select(m.Host).where(m.Host.inventory_id == inv_id, m.Host.id.in_(body.ids)).order_by(m.Host.name)
        )
    )
    if missing := set(body.ids) - {h.id for h in hosts}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"ids: not hosts of the inventory: {len(missing)}")
    for h in hosts:
        h.enabled = body.enabled
    commit(session)
    return _hosts_out(session, hosts)


@admin.get("/inventories/{inv_id}/hosts/{id}/jobs", response_model=list[s.HostJobOut])
def host_jobs(
    inv_id: uuid.UUID,
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    start: datetime | None = None,
    end: datetime | None = None,
):
    """Jobs this host took part in that the user can see, newest first, with its results in each; start and
    end: only jobs created in that period (the host page's charts).

    Jobs appear once they're summarized, a few seconds after they finish.
    Delegated results count for the host a task runs for, as in the recap.
    """
    host = _in_inventory(session, acc, m.Host, inv_id, id, VIEW)
    period = [*([m.Job.created_at >= start] if start else []), *([m.Job.created_at < end] if end else [])]
    rows = session.execute(
        select(m.JobHostSummary, m.Job)
        .join(m.Job, m.Job.id == m.JobHostSummary.job_id)
        .where(m.Job.inventory_id == inv_id, m.JobHostSummary.host == host.name, acc.job_condition(), *period)
        .order_by(m.Job.created_at.desc())
        .limit(limit)
    ).all()
    return [
        s.HostJobOut(**s.JobHostOut.model_validate(summary).model_dump(), job=s.JobOut.model_validate(job))
        for summary, job in rows
    ]


@admin.get("/inventories/{inv_id}/hosts/{id}/facts", response_model=s.HostFactsOut)
def host_facts(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, request: Request, acc: AccessDep):
    """The host's facts as the last job with the fact cache stored them (facts.py)."""
    host = _in_inventory(session, acc, m.Host, inv_id, id, VIEW)
    hours = request.app.state.settings.fact_cache_hours
    row = session.get(m.HostFacts, host.id)
    if row is None:
        return s.HostFactsOut(max_age_hours=hours)
    job = session.get(m.Job, row.job_id) if row.job_id else None
    return s.HostFactsOut(
        facts=row.facts,
        gathered_at=row.gathered_at,
        job_id=row.job_id,
        job_number=job.number if job else None,
        expired=facts.expired(row, hours),
        max_age_hours=hours,
    )


@admin.get("/inventories/{inv_id}/hosts/{id}/fact-changes", response_model=list[s.HostFactChangeOut])
def host_fact_changes(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """What jobs changed in the host's facts, newest first, without the facts that change on every run."""
    host = _in_inventory(session, acc, m.Host, inv_id, id, VIEW)
    rows = session.execute(
        select(m.HostFactChange, m.Job.number)
        .outerjoin(m.Job, m.Job.id == m.HostFactChange.job_id)
        .where(m.HostFactChange.host_id == host.id)
        .order_by(m.HostFactChange.time.desc(), m.HostFactChange.id)
    ).all()
    return [
        s.HostFactChangeOut(id=c.id, time=c.time, job_id=c.job_id, job_number=number, changes=c.changes)
        for c, number in rows
    ]


@admin.delete("/inventories/{inv_id}/hosts/{id}/facts", status_code=204)
def clear_host_facts(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Removes the host's stored facts; the next job gathers them again. What jobs changed in them stays. Needs edit
    on the inventory."""
    host = _in_inventory(session, acc, m.Host, inv_id, id, EDIT)
    row = session.get(m.HostFacts, host.id)
    if row is not None:
        session.delete(row)
        inv = host.inventory
        audit.record(
            session,
            "host.facts_cleared",
            "host",
            host.id,
            host.name,
            organization_id=inv.organization_id,
            team_id=inv.team_id,
            parent=("inventory", inv.id),
        )
    commit(session)


@admin.post("/inventories/{inv_id}/hosts/{id}/host-request-token", response_model=s.HostRequestToken, status_code=201)
def new_host_request_token(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, request: Request, acc: AccessDep):
    """A new token for the host's host requests, in this answer only, to put on the host by other means than a job
    (an image, device management, IaC); the old one stops working. Jobs of templates that take tokens hand this one
    to the host from now on. Needs edit on the inventory."""
    host = _in_inventory(session, acc, m.Host, inv_id, id, EDIT)
    token = host_requests.new_token()
    host.request_token = host_requests.encrypt_token(request.app.state.settings.secret_key, host.id, token)
    commit(session)
    return s.HostRequestToken(token=token)


@admin.delete("/inventories/{inv_id}/hosts/{id}", status_code=204)
def delete_host(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Hand-made hosts only: a source would bring its hosts back with the next sync."""
    host = _in_inventory(session, acc, m.Host, inv_id, id, EDIT)
    if host.claims:
        raise HTTPException(status.HTTP_409_CONFLICT, "comes from an inventory source: remove it there")
    return delete(session, host)


def _groups_out(session, groups: list[m.Group]) -> list[s.GroupOut]:
    eff = inventories.effective_groups(session, groups)
    conns = inventories.group_connections(session, groups)
    out = []
    for g in groups:
        sourced_hosts, sourced_children = inventories.sourced_members(session, g.id)
        out.append(
            s.GroupOut(
                id=g.id,
                name=g.name,
                hosts=sorted(h.name for h in g.hosts),
                children=sorted(c.name for c in g.children),
                vars=eff[g.id].vars,
                priority=eff[g.id].priority,
                credential_id=g.credential_id,
                gateway_id=g.gateway_id,
                zone_id=g.zone_id,
                sourced_credential=_sourced(session, conns[g.id], "credential"),
                sourced_gateway=_sourced(session, conns[g.id], "gateway"),
                sourced_zone=_sourced(session, conns[g.id], "zone"),
                manual=g.manual,
                sources=_source_refs(session, eff[g.id].sources),
                sourced_hosts=sorted(h.name for h in g.hosts if h.id in sourced_hosts),
                sourced_children=sorted(c.name for c in g.children if c.id in sourced_children),
            )
        )
    return out


def _set_members(session, group: m.Group, body) -> None:
    """The hand-made memberships and nestings. Those sources put there stay, whatever the body says."""
    inv_id = group.inventory_id
    sourced_hosts, sourced_children = inventories.sourced_members(session, group.id) if group.id else (set(), set())
    if body.hosts is not None and ("hosts" in body.model_fields_set or isinstance(body, s.In)):
        hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == inv_id, m.Host.name.in_(body.hosts))).all()
        missing = set(body.hosts) - {h.name for h in hosts}
        if missing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"hosts: unknown {sorted(missing)}")
        keep = [h for h in group.hosts if h.id in sourced_hosts and h not in hosts]
        group.hosts = list(hosts) + keep
        session.flush()
        manual = [h.id for h in hosts]
        session.execute(
            update(m.group_hosts)
            .where(m.group_hosts.c.group_id == group.id)
            .values(manual=m.group_hosts.c.host_id.in_(manual) if manual else false())
        )
    if body.children is not None and ("children" in body.model_fields_set or isinstance(body, s.In)):
        children = session.scalars(
            select(m.Group).where(m.Group.inventory_id == inv_id, m.Group.name.in_(body.children))
        ).all()
        missing = set(body.children) - {c.name for c in children}
        if missing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"children: unknown {sorted(missing)}")
        kept = [c for c in group.children if c.id in sourced_children and c not in children]
        group.children = list(children) + kept
        _check_group_cycles(group)
        session.flush()
        manual = [c.id for c in children]
        session.execute(
            update(m.group_children)
            .where(m.group_children.c.parent_id == group.id)
            .values(manual=m.group_children.c.child_id.in_(manual) if manual else false())
        )


def _check_group_cycles(group: m.Group) -> None:
    def walk(g: m.Group, path: tuple[uuid.UUID, ...]) -> None:
        for c in g.children:
            if c.id in path or c is group:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "children: group cycle")
            walk(c, path + (c.id,))

    walk(group, (group.id,))


@admin.get("/inventories/{inv_id}/groups", response_model=list[s.GroupOut])
def list_groups(inv_id: uuid.UUID, session: SessionDep, acc: AccessDep):
    _owned(session, acc, "inventory", inv_id, VIEW)
    return _groups_out(
        session, list(session.scalars(select(m.Group).where(m.Group.inventory_id == inv_id).order_by(m.Group.name)))
    )


@admin.post("/inventories/{inv_id}/groups", response_model=s.GroupOut, status_code=201)
def create_group(inv_id: uuid.UUID, body: s.GroupIn, session: SessionDep, acc: AccessDep):
    inv = _owned(session, acc, "inventory", inv_id, EDIT)
    _check_refs(session, acc, inv, body)
    group = m.Group(id=uuid.uuid4(), inventory_id=inv_id, **body.model_dump(exclude={"hosts", "children"}))
    session.add(group)
    _set_members(session, group, body)
    commit(session)
    return _groups_out(session, [group])[0]


@admin.get("/inventories/{inv_id}/groups/{id}", response_model=s.GroupOut)
def get_group(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _groups_out(session, [_in_inventory(session, acc, m.Group, inv_id, id, VIEW)])[0]


@admin.patch("/inventories/{inv_id}/groups/{id}", response_model=s.GroupOut)
def update_group(inv_id: uuid.UUID, id: uuid.UUID, body: s.GroupPatch, session: SessionDep, acc: AccessDep):
    """On a group a source reports, the hand-made memberships, credential_id, gateway_id and zone_id can change."""
    group = _in_inventory(session, acc, m.Group, inv_id, id, EDIT)
    if group.claims and body.model_fields_set - {"credential_id", "gateway_id", "zone_id", "hosts", "children"}:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "comes from an inventory source: only its hand-made hosts and children, "
            "credential_id, gateway_id and zone_id can change",
        )
    _check_refs(session, acc, group.inventory, body, current=group)
    apply(group, body, skip=("hosts", "children"))
    _set_members(session, group, body)
    commit(session)
    return _groups_out(session, [group])[0]


def _group_host_names(group: m.Group) -> set[str]:
    """The hosts in a group: its own and its child groups', at any depth."""
    names: set[str] = set()
    seen: set[uuid.UUID] = set()
    todo = [group]
    while todo:
        g = todo.pop()
        if g.id in seen:
            continue
        seen.add(g.id)
        names.update(h.name for h in g.hosts)
        todo.extend(g.children)
    return names


@admin.get("/inventories/{inv_id}/groups/{id}/jobs", response_model=list[s.GroupJobOut])
def group_jobs(
    inv_id: uuid.UUID,
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    start: datetime | None = None,
    end: datetime | None = None,
):
    """Jobs the group's hosts took part in that the user can see, newest first: per job, its hosts (those in the
    group now, also through child groups) by their worst result there; start and end: only jobs created in that
    period. As a host's, once the jobs are summarized."""
    group = _in_inventory(session, acc, m.Group, inv_id, id, VIEW)
    names = _group_host_names(group)
    if not names:
        return []
    S = m.JobHostSummary
    period = [*([m.Job.created_at >= start] if start else []), *([m.Job.created_at < end] if end else [])]
    failed = S.failed > 0
    unreachable = and_(S.failed == 0, S.unreachable > 0)
    changed = and_(S.failed == 0, S.unreachable == 0, S.changed > 0)

    def counted(cond):
        return func.count().filter(cond)

    per_job = (
        select(
            S.job_id,
            func.count().label("hosts"),
            counted(failed).label("failed"),
            counted(unreachable).label("unreachable"),
            counted(changed).label("changed"),
            func.max(S.duration).label("duration"),
        )
        .where(S.host.in_(names))
        .group_by(S.job_id)
        .subquery()
    )
    rows = session.execute(
        select(per_job, m.Job)
        .join(m.Job, m.Job.id == per_job.c.job_id)
        .where(m.Job.inventory_id == inv_id, acc.job_condition(), *period)
        .order_by(m.Job.created_at.desc())
        .limit(limit)
    ).all()
    return [
        s.GroupJobOut(
            job=s.JobOut.model_validate(r.Job),
            hosts=r.hosts,
            failed=r.failed,
            unreachable=r.unreachable,
            changed=r.changed,
            ok=r.hosts - r.failed - r.unreachable - r.changed,
            duration=r.duration,
        )
        for r in rows
    ]


@admin.get("/inventories/{inv_id}/groups/{id}/history", response_model=s.AuditOut)
def group_history(
    inv_id: uuid.UUID,
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The group's changes, newest first. For everyone who sees its inventory."""
    _in_inventory(session, acc, m.Group, inv_id, id, VIEW)
    A = m.AuditEntry
    return _history(session, and_(A.object_type == "inventory_group", A.object_id == str(id)), limit, offset)


@admin.delete("/inventories/{inv_id}/groups/{id}", status_code=204)
def delete_group(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, acc: AccessDep):
    group = _in_inventory(session, acc, m.Group, inv_id, id, EDIT)
    if group.claims:
        raise HTTPException(status.HTTP_409_CONFLICT, "comes from an inventory source: remove it there")
    return delete(session, group)


# --- inventory sources ----------------------------


def _sources_out(session, sources: list[m.InventorySource]) -> list[s.InventorySourceOut]:
    ids = [x.id for x in sources]
    counts = (
        dict(
            session.execute(
                select(m.HostSource.source_id, func.count())
                .where(m.HostSource.source_id.in_(ids))
                .group_by(m.HostSource.source_id)
            ).all()
        )
        if ids
        else {}
    )
    return [
        s.InventorySourceOut(
            **{
                f: getattr(x, f)
                for f in s.InventorySourceOut.model_fields
                if f not in ("credential_ids", "host_count", "exclusive_host_count", "sync_step")
            },
            credential_ids=[c.id for c in x.credentials],
            host_count=counts.get(x.id, 0),
            exclusive_host_count=inventories.exclusive_hosts(session, x.id),
            sync_step=_sync_step(
                session, x.sync_job_id, m.Job.kind == "inventory_sync", m.Job.inventory_source_id == x.id
            )
            if x.sync_status == "running" and x.sync_job_id
            else None,
        )
        for x in sources
    ]


def _source(session, acc, inv_id: uuid.UUID, id: uuid.UUID, cap: str) -> m.InventorySource:
    """A source of the inventory; it counts as the inventory."""
    _owned(session, acc, "inventory", inv_id, cap)
    src = session.get(m.InventorySource, id)
    if src is None or src.inventory_id != inv_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "inventory source not found")
    return src


def _check_source(session, acc, inv: m.Inventory, src: m.InventorySource, body, old: dict) -> None:
    """The project and credentials: in the inventory's organization, with use on them (keeping what's there
    needs none); credentials of the kinds a source takes."""

    def refuse(detail: str) -> NoReturn:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)

    if src.kind == source_types.PROJECT:
        if src.project_id is None or not src.path:
            refuse("project_id and path: a source of a project needs both")
        if src.options:
            refuse("options: not for a source of a project")
    else:
        if src.project_id is not None or src.path or src.sync_after_project or body.vault_credential_ids:
            refuse("project_id, path, sync_after_project, vault_credential_ids: only for a source of a project")
        if bad := source_types.refused(src.kind, src.options):
            refuse(f"options: {', '.join(bad)} can't be set here (the server and login come from the credential)")
    with session.no_autoflush:
        use_ref(
            session, acc, "project", src.project_id, "project_id", inv.organization_id, current=old.get("project_id")
        )
        proxy = use_ref(
            session,
            acc,
            "credential",
            src.proxy_credential_id,
            "proxy_credential_id",
            inv.organization_id,
            current=old.get("proxy_credential_id"),
        )
        ca = use_ref(
            session,
            acc,
            "credential",
            src.ca_credential_id,
            "ca_credential_id",
            inv.organization_id,
            current=old.get("ca_credential_id"),
        )
        use_ref(
            session,
            acc,
            "execution_environment",
            src.execution_environment_id,
            "execution_environment_id",
            inv.organization_id,
            current=old.get("execution_environment_id"),
        )
        machine = use_ref(
            session,
            acc,
            "credential",
            src.credential_id,
            "credential_id",
            inv.organization_id,
            current=old.get("credential_id"),
        )
        use_ref(
            session, acc, "gateway", src.gateway_id, "gateway_id", inv.organization_id, current=old.get("gateway_id")
        )
    _zone_ref(session, src.zone_id)
    if proxy is not None and proxy.kind != "proxy":
        refuse("proxy_credential_id: not a proxy credential")
    if ca is not None and ca.kind != "ca":
        refuse("ca_credential_id: not a CA credential")
    if machine is not None and machine.kind != "ssh":
        refuse("credential_id: not a machine credential")
    if body.credential_ids is not None and ("credential_ids" in body.model_fields_set or isinstance(body, s.In)):
        src.credentials = environment_credentials(
            session, acc, body.credential_ids, inv.organization_id, "credential_ids", set(old.get("credential_ids", ()))
        )
    if src.kind != source_types.PROJECT and sum(c.kind == src.kind for c in src.credentials) != 1:
        refuse(f"credential_ids: one {src.kind} credential is needed")
    if src.branch is not None:
        project = session.get(m.Project, src.project_id) if src.project_id else None
        if project is None or project.kind != "git" or not project.allow_branch_override:
            refuse("branch: needs a git project that allows a branch per template")
        if src.sync_after_project:
            refuse("sync_after_project: the project's syncs are of its own branch, not the source's")
    if body.vault_credential_ids is not None and (
        "vault_credential_ids" in body.model_fields_set or isinstance(body, s.In)
    ):
        src.vault_credentials = vault_credentials(
            session, acc, body.vault_credential_ids, inv.organization_id, set(old.get("vault_credential_ids", ()))
        )


@admin.get("/inventories/{inv_id}/sources", response_model=list[s.InventorySourceOut])
def list_sources(inv_id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """In their order: later sources' variables win."""
    _owned(session, acc, "inventory", inv_id, VIEW)
    return _sources_out(session, inventories.ordered_sources(session, inv_id))


@admin.post("/inventories/{inv_id}/sources", response_model=s.InventorySourceOut, status_code=201)
def create_source(inv_id: uuid.UUID, body: s.InventorySourceIn, session: SessionDep, acc: AccessDep):
    """Added after the others. It holds nothing until it syncs."""
    inv = _owned(session, acc, "inventory", inv_id, EDIT)
    last = session.scalar(select(func.max(m.InventorySource.position)).where(m.InventorySource.inventory_id == inv_id))
    src = m.InventorySource(
        id=uuid.uuid4(),
        inventory_id=inv_id,
        position=(last or 0) + 1,
        **body.model_dump(exclude={"credential_ids", "vault_credential_ids", "path"}),
        path=body.path or "",
    )
    _check_source(session, acc, inv, src, body, {})
    session.add(src)
    commit(session)
    return _sources_out(session, [src])[0]


@admin.get("/inventories/{inv_id}/sources/{id}", response_model=s.InventorySourceOut)
def get_source(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _sources_out(session, [_source(session, acc, inv_id, id, VIEW)])[0]


@admin.patch("/inventories/{inv_id}/sources/{id}", response_model=s.InventorySourceOut)
def update_source(inv_id: uuid.UUID, id: uuid.UUID, body: s.InventorySourcePatch, session: SessionDep, acc: AccessDep):
    """A new project or path takes effect with the next sync; what it holds stays until then. A new enabled
    variable or value takes effect at once, from the variables its hosts have."""
    src = _source(session, acc, inv_id, id, EDIT)
    old = {
        "project_id": src.project_id,
        "proxy_credential_id": src.proxy_credential_id,
        "ca_credential_id": src.ca_credential_id,
        "credential_id": src.credential_id,
        "gateway_id": src.gateway_id,
        "credential_ids": {c.id for c in src.credentials},
        "vault_credential_ids": set(src.vault_credential_ids),
        "execution_environment_id": src.execution_environment_id,
    }
    if "name" in body.model_fields_set and body.name is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "name: can't be empty")
    if "path" in body.model_fields_set and body.path is None:
        body.path = ""
    _no_nulls(body, "credential_ids", "vault_credential_ids", "options", "limit", "verbosity")
    before = (src.enabled_var, src.enabled_value)
    apply(src, body, skip=("credential_ids", "vault_credential_ids"))
    _check_source(session, acc, src.inventory, src, body, old)
    if (src.enabled_var, src.enabled_value) != before:
        inventories.refresh_enabled(session, src)
    commit(session)
    return _sources_out(session, [src])[0]


@admin.post("/inventories/{inv_id}/sources/order", response_model=list[s.InventorySourceOut])
def order_sources(inv_id: uuid.UUID, body: s.SourceOrderIn, session: SessionDep, acc: AccessDep):
    """Sets the order; later sources' variables win, from the next launch on."""
    _owned(session, acc, "inventory", inv_id, EDIT)
    sources = inventories.ordered_sources(session, inv_id)
    if sorted(body.ids) != sorted(x.id for x in sources):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "ids: every source of the inventory, once")
    by_id = {x.id: x for x in sources}
    for i, sid in enumerate(body.ids, start=1):
        by_id[sid].position = i
    commit(session)
    return _sources_out(session, inventories.ordered_sources(session, inv_id))


@admin.delete("/inventories/{inv_id}/sources/{id}", status_code=204)
def delete_source(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Its hosts and groups go too, unless another source or a hand-made entry holds them
    (exclusive_host_count says how many hosts)."""
    src = _source(session, acc, inv_id, id, EDIT)
    session.get(m.Inventory, inv_id, with_for_update=True)  # not while a sync of the inventory is applied
    inventories.remove(session, src)
    return delete(session, src)


def _inventory_sync_job(
    session, src: m.InventorySource, user: m.User | None, trigger: str = "manual", launched_by: str | None = None
) -> m.Job:
    """lifecycle.inventory_sync_job, refused for a git project that was never synced. A source with a branch of its own
    reads that branch: the sync waits for a sync of it (a pending or running one, or one within the project's cache time
    with update on launch, as a template's branch), which _launch_sync starts."""
    project = session.get(m.Project, src.project_id) if src.project_id else None
    if src.branch is None or project is None:
        if project is not None and project.kind == "git" and project.revision is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"project {project.name} of inventory source {src.name} has never been synced"
            )
        return lifecycle.inventory_sync_job(session, src, user, launched_by=launched_by, trigger=trigger)
    if project.kind != "git" or not project.allow_branch_override:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"project {project.name} doesn't allow a branch per template any more: edit inventory source {src.name}",
        )
    cached, sync, _new = _launch_sync(session, project, user, src.branch, launched_by=launched_by)
    job = lifecycle.inventory_sync_job(session, src, user, launched_by=launched_by, trigger=trigger)
    job.project_branch = src.branch
    if cached is not None:
        job.project_revision, job.project_submodules, job.project_content_revision = cached
    else:
        job.project_revision, job.project_submodules, job.project_content_revision = None, [], None
        job.sync_job_id, job.status = sync.id if sync else None, "waiting"
    return job


def _launch_inventory_syncs(
    session, inventory_id: uuid.UUID, user: m.User | None, launched_by: str | None = None
) -> list[m.Job]:
    """The syncs a launch waits for: of the inventory's sources with update on launch, a pending or running
    sync, else a new one unless a successful sync is within the cache time. The sources' rows stay locked
    until commit, so concurrent launches agree and a sync finishing meanwhile sees the waiting job."""
    now = datetime.now(UTC)
    syncs = []
    sources = session.scalars(
        select(m.InventorySource)
        .where(m.InventorySource.inventory_id == inventory_id, m.InventorySource.update_on_launch)
        .order_by(m.InventorySource.id)
        .with_for_update()
    ).all()
    for src in sorted(sources, key=lambda x: (x.position, x.name)):
        if src.sync_status in ("pending", "running") and src.sync_job_id is not None:
            syncs.append(session.get(m.Job, src.sync_job_id))
        elif not (
            src.sync_status == "successful"
            and src.update_cache_seconds
            and src.synced_at
            and now - src.synced_at < timedelta(seconds=src.update_cache_seconds)
        ):
            syncs.append(_inventory_sync_job(session, src, user, trigger="launch", launched_by=launched_by))
    return syncs


@admin.post("/inventories/{inv_id}/sources/{id}/sync", response_model=s.JobOut, status_code=201)
def sync_source(
    inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep, request: Request, found: CurrentSession, acc: AccessDep
):
    """Starts a sync job (kind inventory_sync). Needs use on the inventory; one sync of a source at a time."""
    src = _source(session, acc, inv_id, id, USE)
    session.refresh(src, with_for_update=True)
    if src.sync_status in ("pending", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, "a sync of this source is already running")
    job = _inventory_sync_job(session, src, found.user)
    commit(session)
    _dispatch(request, session, job)
    return job


# --- projects --------------------------------------------------------------------


TASK_START = "playbook_on_task_start"
SYNC_KINDS = ("project_sync", "inventory_sync", "library_sync")


def _task_starts(session, job_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(m.JobEvent)
            .where(m.JobEvent.job_id == job_id, m.JobEvent.event == TASK_START)
        )
        or 0
    )


def _sync_steps(session, projects: list[m.Project]) -> list[m.Project]:
    """Sets sync_step on projects whose sync runs: the sync playbook's tasks started so far, out of the
    tasks the project's last successful sync started. Git reports no overall progress, so none is made
    up: steps is None when there's no earlier sync whose events are still kept."""
    for p in projects:
        if p.sync_status == "running" and p.sync_job_id is not None:
            p.sync_step = _sync_step(session, p.sync_job_id, m.Job.kind == "project_sync", m.Job.project_id == p.id)
    return projects


def _sync_step(session, job_id: uuid.UUID, *earlier) -> s.SyncStep | None:
    """A running sync's step (see _sync_steps), out of the tasks of the latest successful job matching
    earlier; None before its first task."""
    current = session.execute(
        select(m.JobEvent.task)
        .where(m.JobEvent.job_id == job_id, m.JobEvent.event == TASK_START)
        .order_by(m.JobEvent.counter.desc())
        .limit(1)
    ).first()
    if current is None:
        return None
    before = session.scalar(
        select(m.Job.id).where(*earlier, m.Job.status == "successful").order_by(m.Job.finished_at.desc()).limit(1)
    )
    steps = _task_starts(session, before) if before else 0
    step = _task_starts(session, job_id)
    return s.SyncStep(step=min(step, steps) if steps else step, steps=steps or None, task=current.task)


# A project's history: changes of it, its access and webhook secrets.
PROJECT_ACTIVITY = ("project", "grant", "webhook_secret")


def _history(session, cond, limit: int, offset: int) -> dict:
    """An object's history (its Recent changes): the audit entries of cond, newest first, configuration and
    access only. Runs (RUN_ACTIONS: syncs, launches) are on the object's Jobs tab and in the audit log, and
    would push the changes out of the short list."""
    A = m.AuditEntry
    cond = and_(cond, A.action.not_in(RUN_ACTIONS))
    total = session.scalar(select(func.count()).select_from(A).where(cond))
    items = session.scalars(select(A).where(cond).order_by(A.id.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "items": items, "object_types": []}


HistoryTopic = Literal["access", "schedules", "notifications"]
# A tab's Recent changes (topic): the parts of an object its entries are about.
TOPICS: dict[str, tuple[str, ...]] = {
    "access": ("grant",),
    "schedules": ("schedule",),
    "notifications": ("notification_subscription",),
}


def _project_entries(ids: list[str], topic: HistoryTopic | None = None):
    A = m.AuditEntry
    own = and_(A.object_type == "project", A.object_id.in_(ids))
    types = (("grant", "webhook_secret") if topic == "access" else TOPICS[topic]) if topic else PROJECT_ACTIVITY
    parts = and_(A.parent_type == "project", A.parent_id.in_(ids), A.object_type.in_(types))
    return parts if topic else or_(own, parts)


def _sync_started[T: (m.Project, m.LibraryRemoteSource)](session, projects: list[T]) -> list[T]:
    """Sets sync_started_at: when each project's (or remote source's) latest sync started (while it waits: was
    requested)."""
    ids = [p.sync_job_id for p in projects if p.sync_job_id]
    times = (
        {
            i: started or created
            for i, started, created in session.execute(
                select(m.Job.id, m.Job.started_at, m.Job.created_at).where(m.Job.id.in_(ids))
            )
        }
        if ids
        else {}
    )
    for p in projects:
        p.sync_started_at = times.get(p.sync_job_id) if p.sync_job_id else None
    return projects


@admin.get("/projects", response_model=list[s.ProjectOut])
def list_projects(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    return _sync_started(session, _sync_steps(session, _list_owned(session, acc, "project", organization, team)))


@admin.get("/projects/sync-activity", response_model=list[s.DayFigures])
def projects_sync_activity(
    session: SessionDep,
    acc: AccessDep,
    start: datetime,
    end: datetime,
    tz: str = "UTC",
    organization: uuid.UUID | None = None,
    team: uuid.UUID | None = None,
    by_project: bool = False,
):
    """The projects list's sync activity: the syncs of the projects the user can see (organization, team: as for
    the list) between start and end, per day in tz, by how they ended. Days without syncs are left out.
    by_project: per day and project (object_id), so the list can add up the projects its filters leave."""
    ids = [p.id for p in _list_owned(session, acc, "project", organization, team)]
    return _sync_activity(
        session,
        m.Job.kind == "project_sync",
        m.Job.project_id.in_(ids),
        start=start,
        end=end,
        tz=tz,
        by=m.Job.project_id if by_project else None,
    )


def _sync_activity(
    session, *conds, start: datetime, end: datetime, tz: str, durations: bool = False, by=None
) -> list[s.DayFigures]:
    """The jobs matching conds created between start and end, per day in tz, by how they ended (and with
    durations, the median and 95th percentile of the finished ones). Days without any are left out. by: a
    column (a job's project) to count per day and its value too, as object_id."""
    try:
        ZoneInfo(tz)
    except ValueError, ZoneInfoNotFoundError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "tz: not a time zone") from None
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start and end: with a time zone")
    if not start < end or end - start > timedelta(days=MAX_STATS_DAYS):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"start before end, at most {MAX_STATS_DAYS} days apart"
        )
    J = m.Job
    day = func.date(func.timezone(tz, J.created_at))
    took, done = func.extract("epoch", J.finished_at - J.started_at), J.finished_at.is_not(None)
    timing = (
        [
            func.percentile_cont(0.5).within_group(took).filter(done),
            func.percentile_cont(0.95).within_group(took).filter(done),
        ]
        if durations
        else []
    )
    per = [by] if by is not None else []
    rows = session.execute(
        select(
            day,
            *per,
            func.count(),
            func.count().filter(J.status == "successful"),
            func.count().filter(J.status == "failed"),
            func.count().filter(J.status == "error"),
            func.count().filter(J.status == "canceled"),
            *timing,
        )
        .where(*conds, J.created_at >= start, J.created_at < end)
        .group_by(day, *per)
        .order_by(day, *per)
    )
    out = []
    for d, *row in rows:
        of = row.pop(0) if per else None
        n, ok, bad, err, gone, *rest = row
        out.append(
            s.DayFigures(
                day=d,
                runs=n,
                median_duration=(rest or [None])[0],
                p95_duration=rest[1] if rest else None,
                successful=ok,
                failed=bad,
                error=err,
                canceled=gone,
                object_id=of,
            )
        )
    return out


def _check_project(session, acc, p: m.Project, old: dict | None = None) -> None:
    """git needs a URL, local a path; the credentials are a source control and a proxy credential with
    use on them (old: the values before a change); CAs are PEM certificates, stored normalized."""
    old = old or {}

    def refuse(detail: str) -> NoReturn:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)

    if p.kind == "git":
        if not p.url:
            refuse("url: required for git projects")
        if p.path is not None:
            refuse("path: only for local projects")
        with session.no_autoflush:
            cred = use_ref(
                session,
                acc,
                "credential",
                p.credential_id,
                "credential_id",
                p.organization_id,
                current=old.get("credential_id"),
            )
            proxy_cred = use_ref(
                session,
                acc,
                "credential",
                p.proxy_credential_id,
                "proxy_credential_id",
                p.organization_id,
                current=old.get("proxy_credential_id"),
            )
            ca_cred = use_ref(
                session,
                acc,
                "credential",
                p.ca_credential_id,
                "ca_credential_id",
                p.organization_id,
                current=old.get("ca_credential_id"),
            )
        if cred is not None and cred.kind != "scm":
            refuse("credential_id: not a source control credential")
        if proxy_cred is not None and proxy_cred.kind != "proxy":
            refuse("proxy_credential_id: not a proxy credential")
        if ca_cred is not None and ca_cred.kind != "ca":
            refuse("ca_credential_id: not a CA credential")
    else:
        if not p.path:
            refuse("path: required for local projects")
        if p.url is not None or p.branch is not None or p.credential_id is not None:
            refuse("url, branch and credential_id: only for git projects")
        if (
            p.update_on_launch
            or p.allow_branch_override
            or p.track_submodules
            or p.lfs
            or p.proxy_credential_id
            or p.proxy_direct
            or p.ca_credential_id
            or p.skip_tls_verify
            or p.sync_on_push
        ):
            refuse(
                "update_on_launch, allow_branch_override, track_submodules, lfs, proxy_credential_id, proxy_direct, "
                "ca_credential_id, skip_tls_verify and sync_on_push: only for git projects"
            )
    if p.proxy_direct and p.proxy_credential_id:
        refuse("proxy_direct and proxy_credential_id: one or the other")


MAX_CA_CERTIFICATES = 64


def _pem_certificates(text: str, field: str) -> str | None:
    """The certificates in a PEM text, normalized; None for an empty text."""
    if not text.strip():
        return None
    try:
        certs_ = x509.load_pem_x509_certificates(text.encode())
    except ValueError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: not PEM certificates (-----BEGIN CERTIFICATE-----)"
        ) from None
    if len(certs_) > MAX_CA_CERTIFICATES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: at most {MAX_CA_CERTIFICATES} certificates"
        )
    return "".join(c.public_bytes(serialization.Encoding.PEM).decode() for c in certs_)


@admin.post("/projects", response_model=s.ProjectOut, status_code=201)
def create_project(body: s.ProjectIn, session: SessionDep, acc: AccessDep):
    """kind defaults to local with a path, git otherwise. A git project needs a sync before launching."""
    kind = body.kind or ("local" if body.path is not None else "git")
    project = m.Project(**{**body.model_dump(), "kind": kind, **_owner(session, acc, body)})
    _check_project(session, acc, project)
    session.add(project)
    commit(session)
    return _done(acc, "project", project)


@admin.post("/projects/{id}/copy", response_model=s.ProjectOut, status_code=201)
def copy_project(id: uuid.UUID, body: s.ObjectCopyIn, session: SessionDep, acc: AccessDep):
    """A new project with the same source and settings, of the same owner, not synced yet. Its webhook secrets,
    schedules, grants and notifications stay the original's. Needs view on it and what creating the copy needs."""
    project = _owned(session, acc, "project", id, VIEW)
    commands.unchangeable(project, "copied")
    return create_project(_copy_body(project, s.ProjectIn, name=body.name), session, acc)


@admin.get("/projects/{id}", response_model=s.ProjectOut)
def get_project(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _sync_started(session, _sync_steps(session, [_owned(session, acc, "project", id, VIEW)]))[0]


@admin.get("/projects/{id}/usage", response_model=s.ProjectUsage)
def project_usage(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The templates, inventory sources and the Library's remote sources that use it: those the user can see, and
    how many others there are. While any does, it can't be deleted."""
    project = _owned(session, acc, "project", id, VIEW)
    uses: list[s.ProjectUse] = []
    hidden = 0
    for t in session.scalars(select(m.Template).where(m.Template.project_id == project.id).order_by(m.Template.name)):
        if VIEW in acc.template(t):
            uses.append(s.ProjectUse(id=t.id, name=t.name, kind="template", path=t.playbook))
        else:
            hidden += 1
    inventories: dict[uuid.UUID, m.Inventory | None] = {}
    for src in session.scalars(
        select(m.InventorySource).where(m.InventorySource.project_id == project.id).order_by(m.InventorySource.name)
    ):
        if src.inventory_id not in inventories:
            inv = session.get(m.Inventory, src.inventory_id)
            inventories[src.inventory_id] = inv if inv is not None and VIEW in acc.owned("inventory", inv) else None
        if inv := inventories[src.inventory_id]:
            uses.append(
                s.ProjectUse(
                    id=src.id,
                    name=f"{inv.name}: {src.name}",
                    kind="inventory_source",
                    path=src.path,
                    inventory_id=inv.id,
                )
            )
        else:
            hidden += 1
    for rs in session.scalars(
        select(m.LibraryRemoteSource)
        .where(m.LibraryRemoteSource.project_id == project.id)
        .order_by(m.LibraryRemoteSource.name)
    ):
        if VIEW in acc.owned("remote_source", rs):
            role = ", ".join(r["name"] for r in rs.roles[:3]) + (", …" if len(rs.roles) > 3 else "")
            uses.append(s.ProjectUse(id=rs.id, name=rs.name, kind="remote_source", path=role))
        else:
            hidden += 1
    return s.ProjectUsage(uses=uses, hidden=hidden)


@admin.get("/projects/{id}/history", response_model=s.AuditOut)
def project_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: HistoryTopic | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The project's entries in the audit log, newest first: its changes, access and webhook secrets; topic: only
    access and webhook secrets, its schedules or its notifications. Not its syncs (RUN_ACTIONS). For everyone who
    sees the project."""
    _owned(session, acc, "project", id, VIEW)
    return _history(session, _project_entries([str(id)], topic), limit, offset)


@admin.get("/projects/{id}/playbooks", response_model=s.BranchPlaybooks)
def branch_playbooks(id: uuid.UUID, session: SessionDep, acc: AccessDep, branch: str | None = None):
    """The playbooks of the latest successful sync of branch (without: the project's own branch); 404 if
    it was never synced. For templates with a branch of their own."""
    project = _owned(session, acc, "project", id, VIEW)
    branch = branch or project.branch
    sync = session.scalars(
        select(m.Job)
        .where(
            m.Job.kind == "project_sync",
            m.Job.project_id == project.id,
            m.Job.status == "successful",
            func.jsonb_typeof(m.Job.project_playbooks) == "array",  # syncs from before playbooks were kept: none
            m.Job.project_branch.is_(None) if branch is None else m.Job.project_branch == branch,
        )
        .order_by(m.Job.finished_at.desc())
        .limit(1)
    ).first()
    if sync is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"branch {branch or '(default)'} wasn't synced yet")
    return s.BranchPlaybooks.model_validate(
        {
            "branch": branch,
            "revision": sync.project_revision,
            "synced_at": sync.finished_at,
            "playbooks": sync.project_playbooks,
        }
    )


@admin.patch("/projects/{id}", response_model=s.ProjectOut)
def update_project(id: uuid.UUID, body: s.ProjectPatch, session: SessionDep, acc: AccessDep):
    project = _owned(session, acc, "project", id, EDIT)
    commands.unchangeable(project, "changed")
    old = {
        "credential_id": project.credential_id,
        "proxy_credential_id": project.proxy_credential_id,
        "ca_credential_id": project.ca_credential_id,
    }
    _no_nulls(body, "name", "path" if project.kind == "local" else "url")
    _move_owner(session, acc, project, body)
    apply(project, body, skip=("team_id",))
    _check_project(session, acc, project, old)
    if not project.sync_on_push:
        project.webhook_pending = False
    commit(session)
    return _done(acc, "project", project)


@admin.post("/projects/{id}/sync", response_model=s.JobOut, status_code=201)
def sync_project(id: uuid.UUID, session: SessionDep, request: Request, found: CurrentSession, acc: AccessDep):
    """Starts a sync job (kind project_sync). Needs use on the project; one sync at a time."""
    project = _owned(session, acc, "project", id, USE)
    if project.kind != "git":
        raise HTTPException(status.HTTP_409_CONFLICT, "only git projects are synced")
    session.refresh(project, with_for_update=True)
    if project.sync_status in ("pending", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, "a sync of this project is already running")
    job = _sync_job(session, project, found.user)
    commit(session)
    _dispatch(request, session, job)
    return job


MAX_STATS_DAYS = 400
T_ = TypeVar("T_")
# A Statistics tab's filter: any of the values given (?inventory=a&inventory=b), all without.
StatsFilter = Annotated[list[T_] | None, Query()]


@admin.get("/projects/{id}/stats", response_model=s.ProjectStatsOut)
def project_stats(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    start: datetime,
    end: datetime,
    template: StatsFilter[uuid.UUID] = None,
    inventory: StatsFilter[uuid.UUID] = None,
    branch: StatsFilter[str] = None,
    ee: StatsFilter[str] = None,
    tz: str = "UTC",
    syncs: bool = False,
):
    """The project's statistics tab: the playbook jobs that ran the project between start and end, each
    figure against the period of the same length before; per day (in tz) by result and duration; by weekday
    and hour; the most run playbooks and the templates and inventories that fail most; new commits; and the
    health of its syncs. Each filter may be given several times (any of them); branch "default": jobs without a
    branch. syncs: its syncs count too (not in playbook usage), as on its Jobs tab."""
    project = _owned(session, acc, "project", id, VIEW)
    return _stats(
        session,
        [m.Job.project_id == project.id],
        project,
        start,
        end,
        template,
        inventory,
        branch,
        ee,
        tz,
        kinds=("playbook", "project_sync") if syncs else ("playbook",),
    )


@admin.get("/templates/{id}/stats", response_model=s.ProjectStatsOut)
def template_stats(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    start: datetime,
    end: datetime,
    inventory: StatsFilter[uuid.UUID] = None,
    branch: StatsFilter[str] = None,
    ee: StatsFilter[str] = None,
    tz: str = "UTC",
):
    """The template's statistics, as the project's: its jobs (with any project it used), and the new commits
    and sync health of its project now (of its own branch, if it has one, unless branch is given)."""
    t = _template(session, acc, id, VIEW)
    project = session.get(m.Project, t.project_id)
    syncs_branch = branch or ([t.branch] if t.branch else None)
    return _stats(
        session,
        [m.Job.template_id == t.id],
        project,
        start,
        end,
        None,
        inventory,
        branch,
        ee,
        tz,
        syncs_branch=syncs_branch,
    )


@admin.get("/inventories/{id}/usage", response_model=s.InventoryUsage)
def inventory_usage(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The templates that use it: those the user can see, and how many others there are. While any does, it can't be
    deleted."""
    inv = _owned(session, acc, "inventory", id, VIEW)
    uses: list[s.InventoryUse] = []
    hidden = 0
    for t in session.scalars(select(m.Template).where(m.Template.inventory_id == inv.id).order_by(m.Template.name)):
        if VIEW in acc.template(t):
            uses.append(s.InventoryUse(id=t.id, name=t.name, playbook=t.playbook))
        else:
            hidden += 1
    return s.InventoryUsage(uses=uses, hidden=hidden)


@admin.get("/inventories/{id}/stats", response_model=s.ProjectStatsOut)
def inventory_stats(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    start: datetime,
    end: datetime,
    template: StatsFilter[uuid.UUID] = None,
    ee: StatsFilter[str] = None,
    tz: str = "UTC",
    syncs: bool = False,
):
    """The inventory's statistics, as a project's: the playbook jobs that ran on it (syncs: its sources' syncs
    too, not in template usage), with the templates that used it most and its hosts that failed most, and the
    health of its sources' syncs."""
    inv = _owned(session, acc, "inventory", id, VIEW)
    return _stats(
        session,
        [m.Job.inventory_id == inv.id],
        None,
        start,
        end,
        template,
        None,
        None,
        ee,
        tz,
        kinds=("playbook", "inventory_sync") if syncs else ("playbook",),
        inventory_of=inv,
    )


def _branches(column, branches: list[str]):
    """Any of the branches; "default": none given (the project's own)."""
    return or_(*[column.is_(None) if b == "default" else column == b for b in branches])


def _stats(
    session,
    own: list,
    project: m.Project | None,
    start: datetime,
    end: datetime,
    template: list[uuid.UUID] | None,
    inventory: list[uuid.UUID] | None,
    branch: list[str] | None,
    ee: list[str] | None,
    tz: str,
    syncs_branch: list[str] | None = None,
    kinds: tuple[str, ...] = ("playbook",),
    inventory_of: m.Inventory | None = None,
) -> s.ProjectStatsOut:
    """Statistics of the jobs of kinds (playbook jobs, and syncs) matching own (and the filters), with project's
    commits and syncs; or, for an inventory (inventory_of), its templates and failing hosts and its sources'
    syncs."""
    syncs_branch = branch if syncs_branch is None else syncs_branch
    try:
        ZoneInfo(tz)
    except ValueError, ZoneInfoNotFoundError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "tz: not a time zone") from None
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start and end: with a time zone")
    if not start < end or end - start > timedelta(days=MAX_STATS_DAYS):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"start before end, at most {MAX_STATS_DAYS} days apart"
        )
    J = m.Job
    duration = func.extract("epoch", J.finished_at - J.started_at)
    finished = J.status.in_(("successful", "failed", "error"))

    def jobs(lo: datetime, hi: datetime):
        conds = [J.kind.in_(kinds), *own, J.created_at >= lo, J.created_at < hi]
        if template:
            conds.append(J.template_id.in_(template))
        if inventory:
            conds.append(J.inventory_id.in_(inventory))
        if branch:
            conds.append(_branches(J.project_branch, branch))
        if ee:
            conds.append(J.ee_image.in_(ee))
        return conds

    def figures(lo: datetime, hi: datetime) -> tuple:
        row = session.execute(
            select(
                func.count(),
                func.count().filter(J.status == "successful"),
                func.count().filter(finished),
                func.percentile_cont(0.5).within_group(duration).filter(J.finished_at.is_not(None)),
            ).where(*jobs(lo, hi))
        ).one()
        hosts = session.scalar(
            select(func.count(func.distinct(m.JobHostSummary.host)))
            .join(J, J.id == m.JobHostSummary.job_id)
            .where(*jobs(lo, hi))
        )
        runs, ok, done, median = row
        return runs, (100.0 * ok / done) if done else None, median, hosts or 0

    before = start - (end - start)
    now, prev = figures(start, end), figures(before, start)
    local = func.timezone(tz, J.created_at)
    day = func.date(local)
    took = J.finished_at.is_not(None)
    days = [
        s.DayFigures(
            day=d, runs=n, median_duration=med, p95_duration=p95, successful=ok, failed=bad, error=err, canceled=gone
        )
        for d, n, med, p95, ok, bad, err, gone in session.execute(
            select(
                day,
                func.count(),
                func.percentile_cont(0.5).within_group(duration).filter(took),
                func.percentile_cont(0.95).within_group(duration).filter(took),
                func.count().filter(J.status == "successful"),
                func.count().filter(J.status == "failed"),
                func.count().filter(J.status == "error"),
                func.count().filter(J.status == "canceled"),
            )
            .where(*jobs(start, end))
            .group_by(day)
            .order_by(day)
        )
    ]
    bad = J.status.in_(("failed", "error"))
    playbooks = [
        s.PlaybookUse(playbook=pb, runs=n, failed=f)
        for pb, n, f in session.execute(
            select(J.playbook, func.count(), func.count().filter(bad))
            .where(*jobs(start, end), J.kind == "playbook")
            .group_by(J.playbook)
            .order_by(func.count().desc(), J.playbook)
            .limit(8)
        )
    ]
    Inv = m.Inventory
    hotspots = [
        s.Hotspot(template_id=t, template_name=tn, inventory_id=i, inventory_name=iname, failed=n)
        for t, tn, i, iname, n in session.execute(
            select(J.template_id, J.template_name, J.inventory_id, Inv.name, func.count())
            .outerjoin(Inv, Inv.id == J.inventory_id)
            .where(*jobs(start, end), bad)
            .group_by(J.template_id, J.template_name, J.inventory_id, Inv.name)
            .order_by(func.count().desc(), J.template_name)
            .limit(8)
        )
    ]
    # New commits: syncs whose commit differs from the sync before them on their branch, over all time.
    previous = func.lag(J.project_revision).over(partition_by=J.project_branch, order_by=J.created_at).label("previous")
    synced = (
        select(J.id, J.created_at, J.project_revision, J.project_branch, previous)
        .where(
            J.kind == "project_sync",
            J.project_id == (project.id if project is not None else None),
            J.status == "successful",
            J.project_revision.is_not(None),
            *([_branches(J.project_branch, syncs_branch)] if syncs_branch else []),
        )
        .subquery()
    )
    commits = (
        [
            s.NewCommit(time=c, revision=r, branch=b, job_id=i)
            for i, c, r, b in session.execute(
                select(synced.c.id, synced.c.created_at, synced.c.project_revision, synced.c.project_branch)
                .where(
                    synced.c.previous.is_distinct_from(synced.c.project_revision),
                    synced.c.created_at >= start,
                    synced.c.created_at < end,
                )
                .order_by(synced.c.created_at)
            )
        ]
        if project is not None
        else []
    )

    heatmap = [[0] * 24 for _ in range(7)]
    dow_, hour_ = func.extract("isodow", local), func.extract("hour", local)
    for dow, hour, n in session.execute(
        select(dow_, hour_, func.count()).where(*jobs(start, end)).group_by(dow_, hour_)
    ):
        heatmap[int(dow) - 1][int(hour)] = n

    sync_conds = (
        [J.kind == "inventory_sync", J.inventory_id == inventory_of.id]
        if inventory_of is not None
        else [J.kind == "project_sync", J.project_id == (project.id if project else None)]
    ) + [J.created_at >= start, J.created_at < end]
    count, ok, done, median = session.execute(
        select(
            func.count(),
            func.count().filter(J.status == "successful"),
            func.count().filter(finished),
            func.percentile_cont(0.5).within_group(duration).filter(J.finished_at.is_not(None)),
        ).where(*sync_conds)
    ).one()
    recent = list(
        reversed(
            session.execute(
                select(J.id, J.status, J.created_at).where(*sync_conds).order_by(J.created_at.desc()).limit(60)
            ).all()
        )
    )
    failed = session.execute(
        select(J.id, J.error)
        .where(*sync_conds, J.status.in_(("failed", "error")))
        .order_by(J.created_at.desc())
        .limit(1)
    ).first()

    templates_used, failing_hosts = [], []
    if inventory_of is not None:
        templates_used = [
            s.TemplateUse(template_id=t, template_name=tn, runs=n, failed=f)
            for t, tn, n, f in session.execute(
                select(J.template_id, J.template_name, func.count(), func.count().filter(bad))
                .where(*jobs(start, end), J.kind == "playbook")
                .group_by(J.template_id, J.template_name)
                .order_by(func.count().desc(), J.template_name)
                .limit(8)
            )
        ]
        H, Ho = m.JobHostSummary, m.Host
        failing_hosts = [
            s.HostFailures(host=h, host_id=hid, failed=f, unreachable=u)
            for h, hid, f, u in session.execute(
                select(
                    H.host,
                    Ho.id,
                    func.count().filter(H.failed > 0, H.unreachable == 0),
                    func.count().filter(H.unreachable > 0),
                )
                .join(J, J.id == H.job_id)
                .outerjoin(Ho, and_(Ho.inventory_id == inventory_of.id, Ho.name == H.host))
                .where(*jobs(start, end), or_(H.failed > 0, H.unreachable > 0))
                .group_by(H.host, Ho.id)
                .order_by(func.count().desc(), H.host)
                .limit(8)
            )
        ]

    period = [J.kind == "playbook", *own, J.created_at >= start, J.created_at < end]

    def names(model, col):
        return [
            s.Named(id=i, name=n)
            for i, n in session.execute(
                select(model.id, model.name)
                .where(model.id.in_(select(col).where(*period).distinct()))
                .order_by(model.name)
            )
        ]

    return s.ProjectStatsOut(
        start=start,
        end=end,
        runs=s.Compared(current=now[0], previous=prev[0]),
        successful_percent=s.Compared(current=now[1], previous=prev[1]),
        median_duration=s.Compared(current=now[2], previous=prev[2]),
        hosts=s.Compared(current=now[3], previous=prev[3]),
        days=days,
        heatmap=heatmap,
        playbooks=playbooks,
        hotspots=hotspots,
        commits=commits,
        templates=templates_used,
        failing_hosts=failing_hosts,
        syncs=s.SyncHealth(
            count=count,
            successful_percent=(100.0 * ok / done) if done else None,
            median_duration=median,
            recent=[s.SyncTick(id=i, status=st, created_at=c) for i, st, c in recent],
            last_failure=(failed.error or "failed") if failed else None,
            last_failure_job_id=failed.id if failed else None,
        ),
        filters=s.StatsFilters(
            templates=names(m.Template, J.template_id),
            inventories=names(m.Inventory, J.inventory_id),
            branches=sorted(
                set(session.scalars(select(J.project_branch).where(*period).distinct())),
                key=lambda b: (b is not None, b or ""),
            )
            if project is not None
            else [],
            ee_images=sorted(x for x in session.scalars(select(J.ee_image).where(*period).distinct()) if x),
        ),
    )


@admin.get("/projects/{id}/content", response_model=s.ContentOut)
def project_content(id: uuid.UUID, session: SessionDep, acc: AccessDep, branch: str | None = None):
    """What the latest successful sync of branch (without: the project's own branch) found: playbooks with
    their first play's name and their plays' options, roles and collections. 404 before a
    sync that
    reported it."""
    project = _owned(session, acc, "project", id, VIEW)
    branch = branch or project.branch
    sync = session.scalars(
        select(m.Job)
        .where(
            m.Job.kind == "project_sync",
            m.Job.project_id == project.id,
            m.Job.status == "successful",
            func.jsonb_typeof(m.Job.project_catalog) == "object",
            m.Job.project_branch.is_(None) if branch is None else m.Job.project_branch == branch,
        )
        .order_by(m.Job.finished_at.desc())
        .limit(1)
    ).first()
    if sync is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no content of branch {branch or '(default)'} yet: sync it")
    c = sync.project_catalog or {}
    return s.ContentOut.model_validate(
        {
            "branch": branch,
            "revision": sync.project_revision,
            "content_revision": sync.project_content_revision,
            "synced_at": sync.finished_at,
            "job_id": sync.id,
            "playbooks": c.get("playbooks", []),
            "roles": c.get("roles", []),
            "collections": c.get("collections", []),
        }
    )


MAX_WEBHOOK_SECRETS = 10


def _webhooks_out(project: m.Project) -> s.WebhooksOut:
    return s.WebhooksOut(
        path=f"/api/webhooks/projects/{project.id}",
        sync_on_push=project.sync_on_push,
        secrets=[s.WebhookSecretOut.model_validate(x) for x in project.webhook_secrets],
    )


@admin.get("/projects/{id}/webhook-secrets", response_model=s.WebhooksOut)
def list_webhook_secrets(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Sync on push: the URL and the secrets' names, who made them, when, and when they were last used."""
    return _webhooks_out(_owned(session, acc, "project", id, VIEW))


@admin.post("/projects/{id}/webhook-secrets", response_model=s.WebhookSecretMade, status_code=201)
def create_webhook_secret(
    id: uuid.UUID, body: s.WebhookSecretIn, session: SessionDep, request: Request, found: CurrentSession, acc: AccessDep
):
    """A new secret for sync on push, in this answer only. Needs admin: a secret lets a git server start
    syncs, as a role would."""
    project = _owned(session, acc, "project", id, ADMIN)
    if project.kind != "git":
        raise HTTPException(status.HTTP_409_CONFLICT, "only git projects are synced")
    session.refresh(project, with_for_update=True)
    if any(w.name == body.name for w in project.webhook_secrets):
        raise HTTPException(status.HTTP_409_CONFLICT, f"a webhook secret named {body.name} exists")
    if len(project.webhook_secrets) >= MAX_WEBHOOK_SECRETS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"at most {MAX_WEBHOOK_SECRETS} webhook secrets per project")
    secret = webhooks.new_secret()
    made = m.WebhookSecret(
        id=uuid.uuid4(),
        project_id=project.id,
        name=body.name,
        created_by=found.user.username,
        secret=webhooks.encrypt(request.app.state.settings.secret_key, project.id, secret),
    )
    session.add(made)
    commit(session)
    session.refresh(made)
    return s.WebhookSecretMade(
        id=made.id,
        name=made.name,
        created_by=made.created_by,
        created_at=made.created_at,
        last_used_at=None,
        secret=secret,
    )


@admin.patch("/projects/{id}/webhook-secrets/{secret_id}", response_model=s.WebhookSecretOut)
def rename_webhook_secret(
    id: uuid.UUID, secret_id: uuid.UUID, body: s.WebhookSecretIn, session: SessionDep, acc: AccessDep
):
    """A new name; the secret stays as it is."""
    project = _owned(session, acc, "project", id, ADMIN)
    made = session.get(m.WebhookSecret, secret_id)
    if made is None or made.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "webhook secret not found")
    if any(w.name == body.name and w.id != made.id for w in project.webhook_secrets):
        raise HTTPException(status.HTTP_409_CONFLICT, f"a webhook secret named {body.name} exists")
    made.name = body.name
    commit(session)
    return made


@admin.delete("/projects/{id}/webhook-secrets/{secret_id}", status_code=204)
def delete_webhook_secret(id: uuid.UUID, secret_id: uuid.UUID, session: SessionDep, acc: AccessDep):
    project = _owned(session, acc, "project", id, ADMIN)
    made = session.get(m.WebhookSecret, secret_id)
    if made is None or made.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "webhook secret not found")
    session.delete(made)
    commit(session)
    return Response(status_code=204)


@router.post("/webhooks/projects/{id}", status_code=202)
async def project_webhook(id: uuid.UUID, request: Request) -> dict:
    """Called by GitHub, GitLab, Gitea or Forgejo (webhooks.py); no session, the project's secret instead."""
    if int(request.headers.get("content-length") or 0) > webhooks.MAX_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "payload too large")
    body = await request.body()
    if len(body) > webhooks.MAX_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "payload too large")
    try:
        return await run_in_threadpool(_webhook, request, id, body)
    except webhooks.WebhookError as e:
        raise HTTPException(e.status, e.detail) from None


def _webhook(request: Request, id: uuid.UUID, body: bytes) -> dict:
    with request.app.state.sessions() as session:
        # Nothing about the request is looked at for projects without sync on push: 404 either way.
        project = session.get(m.Project, id, with_for_update=True)
        if project is None or not project.sync_on_push or not project.webhook_secrets:
            raise webhooks.WebhookError(404, "no sync on push for this project")
        name = webhooks.provider(request.headers)
        session.info["reason"] = f"push ({name})"  # the audit log's actor
        session.info["request"] = request_info(request)
        key = request.app.state.settings.secret_key
        readable = []
        for w in project.webhook_secrets:
            try:
                readable.append((w, webhooks.decrypt(key, project.id, w.secret)))
            except crypto.DecryptError as e:
                log.error("project %s: webhook secret %s: %s; create a new one", project.name, w.id, e)
        if not readable:
            raise webhooks.WebhookError(500, f"the project's webhook secrets {crypto.UNREADABLE}: create a new one")
        used = readable[webhooks.verify(request.headers, body, [(name, x) for _, x in readable])][0]
        used.last_used_at = datetime.now(UTC)
        session.commit()
        event = webhooks.parse(name, request.headers, body)
        if event.kind == "ping":
            return {"result": "pong"}
        if event.kind != "push":
            return {"result": "ignored: not a push"}
        if not webhooks.matches(event, project.branch):
            return {
                "result": f"ignored: {event.ref or 'no ref'} isn't {project.branch or 'the default branch'}"
                + (" (deleted)" if event.deleted else "")
            }
        if project.sync_status == "pending":
            return {"result": "a sync is pending already", "job_id": str(project.sync_job_id)}
        if project.sync_status == "running":
            project.webhook_pending = True
            session.commit()
            return {"result": "syncs again after the running sync", "job_id": str(project.sync_job_id)}
        job = _sync_job(session, project, None, launched_by=f"push ({name})", trigger="webhook")
        session.commit()
        job_id = str(job.id)
    _dispatch(request)
    return {"result": "sync started", "job_id": job_id}


# --- launch by webhook (webhooks.py) -----------------------------------------------------------------


def _template_webhook_out(t: m.Template) -> s.TemplateWebhookOut:
    return s.TemplateWebhookOut(
        path=f"/api/webhooks/templates/{t.id}",
        webhook_enabled=t.webhook_enabled,
        secrets=[s.TemplateWebhookSecretOut.model_validate(x) for x in t.webhook_secrets],
    )


@admin.get("/templates/{id}/webhook-secrets", response_model=s.TemplateWebhookOut)
def list_template_webhook_secrets(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Launch by webhook: the URL, whether it's on, and the secrets' names, sources and status credentials."""
    return _template_webhook_out(_template(session, acc, id, VIEW))


def _secret_source(session, acc, t: m.Template, body: s.TemplateWebhookSecretIn, current: uuid.UUID | None) -> None:
    """A git server's source needs a git project; its credential (kind scm, use on it) only goes with one."""
    if body.source in webhooks.GIT_SOURCES and t.project.kind != "git":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "source: a git server's webhook needs a git project")
    if body.credential_id is not None and body.source not in webhooks.GIT_SOURCES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "credential_id: only a git server takes the job's result"
        )
    cred = use_ref(
        session, acc, "credential", body.credential_id, "credential_id", t.team.organization_id, current=current
    )
    if cred is not None and cred.kind != "scm":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "credential_id: not a source control credential")


def _template_secret(session, acc, id: uuid.UUID, secret_id: uuid.UUID) -> tuple[m.Template, m.TemplateWebhookSecret]:
    t = _template(session, acc, id, ADMIN)
    made = session.get(m.TemplateWebhookSecret, secret_id)
    if made is None or made.template_id != t.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "webhook secret not found")
    return t, made


@admin.post("/templates/{id}/webhook-secrets", response_model=s.TemplateWebhookSecretMade, status_code=201)
def create_template_webhook_secret(
    id: uuid.UUID,
    body: s.TemplateWebhookSecretIn,
    session: SessionDep,
    request: Request,
    found: CurrentSession,
    acc: AccessDep,
):
    """A new secret for the template's webhook, in this answer only. Needs admin: a secret lets another system
    launch the template, as a role would."""
    t = _template(session, acc, id, ADMIN)
    session.refresh(t, with_for_update=True)
    if any(w.name == body.name for w in t.webhook_secrets):
        raise HTTPException(status.HTTP_409_CONFLICT, f"a webhook secret named {body.name} exists")
    if len(t.webhook_secrets) >= MAX_WEBHOOK_SECRETS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"at most {MAX_WEBHOOK_SECRETS} webhook secrets per template")
    _secret_source(session, acc, t, body, None)
    secret = webhooks.new_secret()
    made = m.TemplateWebhookSecret(
        id=uuid.uuid4(),
        template_id=t.id,
        name=body.name,
        source=body.source,
        credential_id=body.credential_id,
        created_by=found.user.username,
        secret=webhooks.encrypt(request.app.state.settings.secret_key, t.id, secret, of="template"),
    )
    session.add(made)
    commit(session)
    session.refresh(made)
    return s.TemplateWebhookSecretMade(**s.TemplateWebhookSecretOut.model_validate(made).model_dump(), secret=secret)


@admin.patch("/templates/{id}/webhook-secrets/{secret_id}", response_model=s.TemplateWebhookSecretOut)
def update_template_webhook_secret(
    id: uuid.UUID, secret_id: uuid.UUID, body: s.TemplateWebhookSecretIn, session: SessionDep, acc: AccessDep
):
    """A new name, source or status credential; the secret stays as it is."""
    t, made = _template_secret(session, acc, id, secret_id)
    if any(w.name == body.name and w.id != made.id for w in t.webhook_secrets):
        raise HTTPException(status.HTTP_409_CONFLICT, f"a webhook secret named {body.name} exists")
    _secret_source(session, acc, t, body, made.credential_id)
    made.name, made.source, made.credential_id = body.name, body.source, body.credential_id
    commit(session)
    session.refresh(made)
    return made


@admin.delete("/templates/{id}/webhook-secrets/{secret_id}", status_code=204)
def delete_template_webhook_secret(id: uuid.UUID, secret_id: uuid.UUID, session: SessionDep, acc: AccessDep):
    _, made = _template_secret(session, acc, id, secret_id)
    session.delete(made)
    commit(session)
    return Response(status_code=204)


@router.post("/webhooks/templates/{id}", status_code=202)
async def template_webhook(id: uuid.UUID, request: Request) -> dict:
    """Called by another system or a git server (webhooks.py); no session, the template's secret instead."""
    if int(request.headers.get("content-length") or 0) > webhooks.MAX_TEMPLATE_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "payload too large")
    body = await request.body()
    if len(body) > webhooks.MAX_TEMPLATE_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "payload too large")
    try:
        return await run_in_threadpool(_template_webhook, request, id, body)
    except webhooks.WebhookError as e:
        raise HTTPException(e.status, e.detail) from None


def _status_target(
    t: m.Template, used: m.TemplateWebhookSecret, launch: webhooks.Launch
) -> tuple[dict | None, str | None]:
    """Where the job's result goes, or why it doesn't: nowhere without the secret's status credential."""
    if used.credential_id is None or used.source not in webhooks.GIT_SOURCES:
        return None, None
    if launch.status is None:
        return None, "the event names no repository to report to"
    if not commit_status.same_server(launch.status.url, t.project.url or ""):
        return None, f"the repository isn't on the project's git server ({commit_status.git_host(t.project.url or '')})"
    return {"provider": launch.status.provider, "url": launch.status.url, "commit": launch.status.commit}, None


def webhook_inputs(t: m.Template, payload: object) -> tuple[dict, dict]:
    """A generic call's survey answers and extra variables: the JSON body's keys named like a survey question
    answer it; the others are extra variables if the template prompts for them, else ignored (callers such as
    NetBox always send fields of their own). They stay in glodrik_webhook_payload either way."""
    if not isinstance(payload, dict):
        return {}, {}
    asked = survey_mod.variables(t.survey) if t.survey is not None and t.survey_enabled else set()
    answers = {k: v for k, v in payload.items() if k in asked}
    extra = {k: v for k, v in payload.items() if k not in asked} if "extra_vars" in t.prompts else {}
    return answers, extra


def _template_webhook(request: Request, id: uuid.UUID, body: bytes) -> dict:
    with request.app.state.sessions() as session:
        # Nothing about the request is looked at for templates without a webhook: 404 either way.
        t = session.get(m.Template, id)
        if t is None or not t.webhook_enabled or not t.webhook_secrets:
            raise webhooks.WebhookError(404, "no webhook for this template")
        key = request.app.state.settings.secret_key
        readable = []
        for w in t.webhook_secrets:
            try:
                readable.append((w, webhooks.decrypt(key, t.id, w.secret, of="template")))
            except crypto.DecryptError as e:
                log.error("template %s: webhook secret %s: %s; create a new one", t.name, w.id, e)
        if not readable:
            raise webhooks.WebhookError(500, f"the template's webhook secrets {crypto.UNREADABLE}: create a new one")
        candidates = [(w.source, x) for w, x in readable]
        used = readable[webhooks.verify(request.headers, body, candidates, of="template")][0]
        used.last_used_at = datetime.now(UTC)
        session.commit()
        launch = webhooks.template_event(used.source, request.headers, body)
        if launch.kind == "ping":
            return {"result": "pong"}
        if launch.kind == "ignored":
            return {"result": f"ignored: {launch.reason}"}
        branch = None
        if launch.event == "push":
            wanted = t.branch or t.project.branch
            if not wanted and launch.default_branch is None:
                return {"result": "ignored: the event names no default branch: set the template's or project's branch"}
            if not webhooks.push_matches(launch, wanted):
                return {"result": f"ignored: {launch.ref or 'no ref'} isn't {wanted or 'the default branch'}"}
        elif launch.event == "pull_request":
            if not t.project.allow_branch_override:
                return {"result": "ignored: pull requests need a project that allows a branch per template"}
            branch = launch.branch
        who = f"webhook ({used.name})"
        session.info["reason"] = who
        session.info["request"] = request_info(request)
        target, why = _status_target(t, used, launch)
        answers, given = webhook_inputs(t, launch.payload) if used.source == "generic" else ({}, {})
        try:
            # Its jobs run for the template's team, without a user: what launch() needs of one is run on the
            # template, which the secret stands for; it chooses nothing the template's prompts would check.
            choices = launch_choices(session, TeamAccess(session, t.team_id, t.team.organization_id), t, {})
            if branch is not None:
                choices.branch = branch
            extra_vars, secrets = launch_vars(t, given, answers, key)
            webhook = {
                "source": used.source,
                "secret": used.name,
                "secret_id": str(used.id),
                "event": launch.event,
                "branch": branch,
                "commit": launch.commit,
                "status": target,
                "status_error": why,
                "vars": sorted((set(answers) | set(given)) - set(secrets)),
                "payload": launch.payload,
            }
            job = _start(
                session,
                request.app.state,
                None,
                t,
                choices,
                extra_vars=extra_vars,
                secrets=secrets,
                trigger="webhook",
                webhook=webhook,
                launched_by=who,
            )
        except HTTPException as e:
            raise webhooks.WebhookError(409, f"not launched: {e.detail}") from None
        return {"result": "launched", "job_id": str(job.id), "number": job.number}


# --- host requests (host_requests.py) ---------------------------------------------


def _host_requests_out(request: Request, t: m.Template) -> s.HostRequestsOut:
    settings = request.app.state.settings
    base = settings.host_request_url
    return s.HostRequestsOut(
        url=f"{base.rstrip('/')}/api/host-requests/templates/{t.id}" if base else None,
        ready=bool(base and settings.host_request_secret),
        enabled=t.host_requests_enabled,
        auth=t.host_request_auth,
        ca_id=t.host_request_ca_id,
        match=[s.HostMatchRule(**r) for r in t.host_request_match],
        reported_address=t.host_request_reported_address,
    )


@admin.get("/templates/{id}/host-requests", response_model=s.HostRequestsOut)
def template_host_requests(id: uuid.UUID, session: SessionDep, request: Request, acc: AccessDep):
    """Where the template's hosts send their requests, and its settings."""
    return _host_requests_out(request, _template(session, acc, id, VIEW))


@admin.patch("/templates/{id}/host-requests", response_model=s.HostRequestsOut)
def update_template_host_requests(
    id: uuid.UUID, body: s.HostRequestsIn, session: SessionDep, request: Request, acc: AccessDep
):
    """How hosts prove who they are and where their jobs connect. Needs admin, as webhook secrets: these decide who
    may launch the template."""
    t = _template(session, acc, id, ADMIN)
    _set_host_requests(session, acc, t, body)
    commit(session)
    session.refresh(t)
    return _host_requests_out(request, t)


@router.post("/host-requests/templates/{id}", status_code=202)
async def host_request(id: uuid.UUID, request: Request) -> dict:
    """A host of the template's inventory asks for a run of itself; no session: its token or client certificate."""
    if int(request.headers.get("content-length") or 0) > host_requests.MAX_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "payload too large")
    body = await request.body()
    if len(body) > host_requests.MAX_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "payload too large")
    try:
        return await run_in_threadpool(_host_request, request, id, body)
    except host_requests.HostRequestError as e:
        raise HTTPException(e.status, e.detail) from None


REFUSED = "the host or its token isn't accepted"


def _requesting_host(session, request: Request, t: m.Template, call: host_requests.Call) -> tuple[m.Host, str]:
    """The host of the template's inventory that made the request, and how it proved it: its own token, or a
    client certificate that the template's CA signed for the host's name."""
    if call.host is None:
        raise host_requests.HostRequestError(400, "host: the host's name in the inventory")
    host = session.scalars(
        select(m.Host).where(m.Host.inventory_id == t.inventory_id, m.Host.name == call.host)
    ).first()
    if t.host_request_auth == "certificate":
        cert = host_requests.client_certificate(request.headers)
        if cert is None:
            raise host_requests.HostRequestError(401, "a client certificate is needed")
        if t.host_request_ca is None or not t.host_request_ca.certificates:
            raise host_requests.HostRequestError(500, "the template's CA credential has no certificates")
        host_requests.verify_certificate(cert, t.host_request_ca.certificates, datetime.now(UTC))
        if host is not None:
            variables = inventories.effective_hosts(session, [host])[host.id].vars | {"inventory_hostname": host.name}
            if host_requests.matches(host_requests.certificate_values(cert), t.host_request_match, variables):
                return host, "certificate"
        raise host_requests.HostRequestError(403, f"the client certificate isn't accepted for {call.host}")
    token = host_requests.bearer(request.headers)
    if token is None:
        raise host_requests.HostRequestError(401, "send the host's token (Authorization: Bearer)")
    if host is None or host.request_token is None:
        raise host_requests.HostRequestError(401, REFUSED)
    try:
        known = host_requests.decrypt_token(request.app.state.settings.secret_key, host.id, host.request_token)
    except crypto.DecryptError:
        raise host_requests.HostRequestError(401, REFUSED) from None
    if not host_requests.same_token(token, known):
        raise host_requests.HostRequestError(401, REFUSED)
    return host, "token"


def _host_request(request: Request, id: uuid.UUID, body: bytes) -> dict:
    settings = request.app.state.settings
    # Only through the proxy's host request port, which adds the secret: without it, the client certificate and
    # address headers could be anyone's. 404 either way, as for a template without host requests.
    if not host_requests.from_proxy(request.headers, settings.host_request_secret):
        raise host_requests.HostRequestError(404, "no host requests here")
    try:
        payload = json.loads(body) if body.strip() else None
    except ValueError:
        raise host_requests.HostRequestError(400, "the body isn't JSON") from None
    call = host_requests.parse(payload)
    with request.app.state.sessions() as session:
        t = session.get(m.Template, id)
        if t is None or not t.host_requests_enabled:
            raise host_requests.HostRequestError(404, "no host requests for this template")
        host, auth = _requesting_host(session, request, t, call)
        active = session.scalars(select(m.Host.id).where(m.Host.id == host.id, inventories.active_hosts())).first()
        if active is None:
            raise host_requests.HostRequestError(409, f"{host.name} is disabled")
        address = None
        if t.host_request_reported_address:
            source = request.headers.get(host_requests.ADDRESS_HEADER) or (
                request.client.host if request.client else ""
            )
            address = call.address or host_requests.ip_address(source, "the request's address")
        running = session.scalars(
            select(m.Job).where(
                m.Job.template_id == t.id,
                m.Job.trigger.in_(("host_request", "relaunch")),
                m.Job.status.in_(("waiting", "pending", "running")),
            )
        ).all()
        if busy := next((j for j in running if (j.host_request or {}).get("host") == host.name), None):
            raise host_requests.HostRequestError(409, f"job {busy.number} for {host.name} is queued or running")
        who = f"host request ({host.name})"
        session.info["reason"] = who
        session.info["request"] = request_info(request)
        answers, given = webhook_inputs(t, call.variables)
        try:
            # For the template's team, without a user, as a webhook's jobs: the host stands for a run of itself.
            choices = launch_choices(session, TeamAccess(session, t.team_id, t.team.organization_id), t, {})
            choices.limit = host.name
            extra_vars, secrets_ = launch_vars(t, given, answers, request.app.state.settings.secret_key)
            job = _start(
                session,
                request.app.state,
                None,
                t,
                choices,
                extra_vars=extra_vars,
                secrets=secrets_,
                trigger="host_request",
                launched_by=who,
                host_request={
                    "host": host.name,
                    "address": address,
                    "auth": auth,
                    "vars": sorted((set(answers) | set(given)) - set(secrets_)),
                },
            )
        except HTTPException as e:
            raise host_requests.HostRequestError(409, f"not launched: {e.detail}") from None
        return {"result": "launched", "job_id": str(job.id), "number": job.number}


def _dispatch(request: Request, session=None, job: m.Job | None = None) -> None:
    """Assigns pending jobs to workers now (dispatch.py); job is reloaded to show its worker."""
    dispatch_now(request.app.state, session, job)


def dispatch_now(s, session=None, job: m.Job | None = None) -> None:
    """_dispatch with the app's state, for callers without a request (the scheduler)."""
    dispatch.dispatch(s.sessions, s.valkey, s.keys, s.settings.worker_offline_seconds)
    if job is not None:
        session.refresh(job)


def _sync_job(
    session,
    project: m.Project,
    user: m.User | None,
    branch: str | None = None,
    launched_by: str | None = None,
    trigger: str = "manual",
) -> m.Job:
    """A pending sync job, not queued yet. Without branch the project's own sync, which updates the
    project when it succeeds; with branch, a template's branch, which leaves the project alone."""
    job = m.Job(
        id=uuid.uuid4(),
        kind="project_sync",
        project_id=project.id,
        project_branch=project.branch if branch is None else branch,
        template_name=project.name,
        organization_id=project.organization_id,
        team_id=project.team_id,
        timeout_seconds=project.sync_timeout_seconds,
        launched_by_id=user.id if user else None,
        launched_by=user.username if user else launched_by,
        trigger=trigger,
    )
    session.add(job)
    session.flush()
    if branch is None:
        project.sync_job_id, project.sync_status = job.id, "pending"
    return job


def _launch_sync(
    session,
    project: m.Project,
    user: m.User | None,
    branch: str | None,
    cache: bool = True,
    launched_by: str | None = None,
) -> tuple[tuple[str, list, str | None] | None, m.Job | None, bool]:
    """For a launch that syncs first (branch None: the project's own branch): ((commit, submodules), None,
    False) when a
    successful sync within the cache time has one, else (None, the sync to wait for, whether it's new).
    A sync of the same branch that is pending or running is waited for instead of starting another.
    The project's row stays locked until commit, so concurrent launches agree, and a sync finishing
    meanwhile (finish_job locks it too) sees the waiting job."""
    session.refresh(project, with_for_update=True)
    now = datetime.now(UTC)
    # The cache time belongs to update on launch; without it, a template's branch is synced every time.
    # A webhook's launch (cache False) runs what was just pushed: never an older sync.
    fresh = timedelta(seconds=project.update_cache_seconds if project.update_on_launch and cache else 0)
    if branch is None:
        if project.sync_status in ("pending", "running") and project.sync_job_id is not None:
            return None, session.get(m.Job, project.sync_job_id), False
        if fresh and project.revision and project.synced_at and now - project.synced_at < fresh:
            return (project.revision, project.submodules, project.content_revision), None, False
    else:
        syncs = select(m.Job).where(
            m.Job.kind == "project_sync", m.Job.project_id == project.id, m.Job.project_branch == branch
        )
        running = session.scalars(
            syncs.where(m.Job.status.in_(("pending", "running"))).order_by(m.Job.created_at.desc())
        ).first()
        if running is not None:
            return None, running, False
        if fresh:
            last = session.scalars(
                syncs.where(
                    m.Job.status == "successful", m.Job.finished_at > now - fresh, m.Job.project_revision.is_not(None)
                ).order_by(m.Job.finished_at.desc())
            ).first()
            if last is not None:
                return (last.project_revision, last.project_submodules, last.project_content_revision), None, False
    return None, _sync_job(session, project, user, branch, launched_by=launched_by, trigger="launch"), True


@admin.delete("/projects/{id}", status_code=204)
def delete_project(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    project = _owned(session, acc, "project", id, EDIT)
    commands.unchangeable(project, "deleted")
    return delete(session, project)


# --- folders ---------------------------------------------------------------------


def _folders(session) -> dict[uuid.UUID, m.Folder]:
    # Hundreds of folders at most: loading them all is simpler than recursive queries.
    return {f.id: f for f in session.scalars(select(m.Folder))}


def _path(folders: dict[uuid.UUID, m.Folder], id: uuid.UUID | None) -> list[str]:
    path = []
    while id is not None:
        f = folders[id]
        path.append(f.name)
        id = f.parent_id
    return path[::-1]


def _subtree(folders: dict[uuid.UUID, m.Folder], id: uuid.UUID) -> set[uuid.UUID]:
    children: dict[uuid.UUID | None, list[uuid.UUID]] = {}
    for f in folders.values():
        children.setdefault(f.parent_id, []).append(f.id)
    out, todo = set(), [id]
    while todo:
        cur = todo.pop()
        out.add(cur)
        todo.extend(children.get(cur, []))
    return out


def _folder_out(session, acc, f: m.Folder) -> s.FolderOut:
    acc.forget_folders()
    count = session.scalar(select(func.count()).select_from(m.Template).where(m.Template.folder_id == f.id))
    return s.FolderOut(
        id=f.id,
        team_id=f.team_id,
        name=f.name,
        parent_id=f.parent_id,
        path=_path(_folders(session), f.id),
        template_count=count,
        access=sorted(acc.folder(f.id)),
    )


def _need_place(acc, team_id: uuid.UUID, folder_id: uuid.UUID | None, cap: str) -> None:
    """A team's top level or a folder, as a place to put things."""
    if folder_id:
        need(acc.folder(folder_id), cap, "folder")
    else:
        _need_team(acc, team_id, cap)


@admin.get("/folders", response_model=list[s.FolderOut])
def list_folders(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    """The folders the user can see, flat, sorted by path; clients build the trees (one per team) from
    parent_id. A folder whose parent the user can't see has a parent_id that isn't in the list.
    organization, team: only those of the organization's teams or of the team."""
    folders = _folders(session)
    teams = None
    if organization is not None:
        teams = set(session.scalars(select(m.Team.id).where(m.Team.organization_id == organization)))
    if team is not None:
        teams = {team} & teams if teams is not None else {team}
    counts = dict(session.execute(select(m.Template.folder_id, func.count()).group_by(m.Template.folder_id)).all())
    out = [
        s.FolderOut(
            id=f.id,
            team_id=f.team_id,
            name=f.name,
            parent_id=f.parent_id,
            path=_path(folders, f.id),
            template_count=counts.get(f.id, 0),
            access=sorted(caps),
        )
        for f in folders.values()
        if (teams is None or f.team_id in teams) and VIEW in (caps := acc.folder(f.id))
    ]
    return sorted(out, key=lambda f: [n.casefold() for n in f.path])


def _place(session, team_id: uuid.UUID | None, parent: m.Folder | None, field: str) -> uuid.UUID:
    """The team of something placed in parent (a folder) or at the top level of team_id."""
    if parent is not None:
        if team_id is not None and team_id != parent.team_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"team_id: {field} is in another team")
        return parent.team_id
    if team_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"team_id: needed without {field}")
    return ref(session, m.Team, team_id, "team_id").id


@admin.post("/folders", response_model=s.FolderOut, status_code=201)
def create_folder(body: s.FolderIn, session: SessionDep, acc: AccessDep):
    """Needs edit on the parent folder, or on the team for its top level."""
    parent = ref(session, m.Folder, body.parent_id, "parent_id")
    team_id = _place(session, body.team_id, parent, "parent_id")
    _need_place(acc, team_id, body.parent_id, EDIT)
    f = m.Folder(id=uuid.uuid4(), name=body.name, parent_id=body.parent_id, team_id=team_id)
    session.add(f)
    commit(session)
    return _folder_out(session, acc, f)


@admin.get("/folders/{id}", response_model=s.FolderOut)
def get_folder(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    f = get_or_404(session, m.Folder, id)
    need(acc.folder(id), VIEW, "folder")
    return _folder_out(session, acc, f)


@admin.patch("/folders/{id}", response_model=s.FolderOut)
def update_folder(id: uuid.UUID, body: s.FolderPatch, session: SessionDep, acc: AccessDep):
    """Rename or move a folder. parent_id null moves it to its team's top level, team_id alone to
    another team's top level. Moving to another team takes its subfolders and templates along; the
    team must be in the same organization."""
    f = get_or_404(session, m.Folder, id)
    need(acc.folder(id), EDIT, "folder")
    fields = body.model_fields_set
    _no_nulls(body, "name", "team_id")
    if "parent_id" in fields or "team_id" in fields:
        parent = None
        if "parent_id" in fields and body.parent_id is not None:
            parent = ref(session, m.Folder, body.parent_id, "parent_id")
            if body.parent_id in _subtree(_folders(session), f.id):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "parent_id: a folder can't move into itself or its subfolders",
                )
        elif "parent_id" not in fields and body.team_id == f.team_id:
            parent = session.get(m.Folder, f.parent_id) if f.parent_id else None  # team unchanged: stays put
        team_id = _place(
            session, body.team_id if "team_id" in fields else (None if parent else f.team_id), parent, "parent_id"
        )
        if (team_id, parent.id if parent else None) != (f.team_id, f.parent_id):
            _need_place(acc, team_id, parent.id if parent else None, EDIT)  # edit where it goes
        if team_id != f.team_id:
            old, new = get_or_404(session, m.Team, f.team_id), get_or_404(session, m.Team, team_id)
            if old.organization_id != new.organization_id:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "team_id: in another organization")
            subtree = _subtree(_folders(session), f.id)
            T = m.Template
            if session.scalar(select(T.id).where(T.folder_id.in_(subtree), T.built_in.is_not(None)).limit(1)):
                raise HTTPException(
                    status.HTTP_409_CONFLICT, f"team_id: {commands.NAME} in it stays with its team: move it out first"
                )
            session.execute(update(m.Folder).where(m.Folder.id.in_(subtree)).values(team_id=team_id))
            session.execute(update(m.Template).where(m.Template.folder_id.in_(subtree)).values(team_id=team_id))
        f.team_id, f.parent_id = team_id, parent.id if parent else None
    if body.name is not None:
        f.name = body.name
    commit(session)
    session.refresh(f)
    return _folder_out(session, acc, f)


@admin.delete("/folders/{id}", status_code=204)
def delete_folder(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Only empty folders can be deleted, so no template disappears by accident."""
    f = get_or_404(session, m.Folder, id)
    need(acc.folder(id), EDIT, "folder")
    if session.scalar(select(func.count()).select_from(m.Folder).where(m.Folder.parent_id == id)) or session.scalar(
        select(func.count()).select_from(m.Template).where(m.Template.folder_id == id)
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "folder is not empty")
    return delete(session, f)


# --- templates and jobs ------------------------------------------------------------


def _templates_out(session, acc, templates: list[m.Template]) -> list[s.TemplateOut]:
    """Templates with their folder path and their latest job."""
    folders = _folders(session)
    ids = [t.id for t in templates]
    last = {}
    if ids:
        rows = session.scalars(
            select(m.Job)
            .where(m.Job.template_id.in_(ids))
            .order_by(m.Job.template_id, m.Job.created_at.desc())
            .ext(distinct_on(m.Job.template_id))
        )
        last = {j.template_id: j for j in rows}
    out = []
    for t in templates:
        o = s.TemplateOut.model_validate(t)
        o.survey_password_defaults = sorted(t.survey_secret_defaults)
        o.folder_path = _path(folders, t.folder_id)
        o.last_job = s.LastJob.model_validate(last[t.id]) if t.id in last else None
        o.access = sorted(acc.template(t))
        out.append(o)
    return out


def _check_template(session, acc, t: m.Template, old: dict | None = None) -> None:
    """References in the template's organization, with use on new ones (old: the values before a change).
    Without autoflush, a conflicting change reaches the database only in commit(), which turns it into a 409."""
    old = old or {}
    with session.no_autoflush:
        org = get_or_404(session, m.Team, t.team_id).organization_id
        use_ref(session, acc, "project", t.project_id, "project_id", org, current=old.get("project_id"))
        use_ref(session, acc, "inventory", t.inventory_id, "inventory_id", org, current=old.get("inventory_id"))
        use_ref(
            session,
            acc,
            "execution_environment",
            t.execution_environment_id,
            "execution_environment_id",
            org,
            current=old.get("execution_environment_id"),
        )
        _machine_credential(session, acc, t.credential_id, "credential_id", org, old.get("credential_id"))
        _check_template_refs(session, t)


def _set_host_requests(session, acc, t: m.Template, body: s.HostRequestsIn) -> None:
    """A template's host request settings from what the body gives. A client certificate needs a CA credential (kind
    ca) of the organization, with use on it unless it's already set; tokens don't take one."""
    given = body.model_fields_set
    current = t.host_request_ca_id
    if "auth" in given and body.auth is not None:
        t.host_request_auth = body.auth
    if "ca_id" in given:
        t.host_request_ca_id = body.ca_id
    if "match" in given and body.match is not None:
        t.host_request_match = [r.model_dump() for r in body.match]
    if "reported_address" in given and body.reported_address is not None:
        t.host_request_reported_address = body.reported_address
    if t.host_request_auth != "certificate":
        t.host_request_ca_id = None
        return
    if t.host_request_ca_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "ca_id: client certificates need a CA credential")
    org = t.team.organization_id
    cred = use_ref(session, acc, "credential", t.host_request_ca_id, "ca_id", org, current)
    if cred is not None and cred.kind != "ca":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "ca_id: not a CA credential")


def _machine_credential(
    session, acc, id: uuid.UUID | None, field: str, organization_id: uuid.UUID, current: uuid.UUID | None
) -> None:
    """A machine credential of the organization, with use on it unless it's already set (current)."""
    cred = use_ref(session, acc, "credential", id, field, organization_id, current=current)
    if cred is not None and cred.kind != "ssh":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: not a machine credential")


def vault_credentials(
    session,
    acc,
    ids: list[uuid.UUID],
    organization_id: uuid.UUID,
    current: Set[uuid.UUID] = frozenset(),
    field: str = "vault_credential_ids",
) -> list[m.Credential]:
    """Vault credentials of the organization, with use on those not already set (current), each vault ID
    once: Ansible gets one --vault-id per credential."""
    if len(set(ids)) != len(ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: each credential once")
    creds: list[m.Credential] = []
    seen: dict[str, str] = {}
    with session.no_autoflush:
        for cid in ids:
            cred = use_ref(
                session, acc, "credential", cid, field, organization_id, current=cid if cid in current else None
            )
            if cred.kind != "vault":
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: {cred.name} isn't a vault credential"
                )
            vault_id = cred.username or "default"
            if vault_id in seen:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"{field}: {seen[vault_id]} and {cred.name} have the same vault ID ({vault_id})",
                )
            seen[vault_id] = cred.name
            creds.append(cred)
    return sorted(creds, key=lambda c: c.name)  # as the template lists them


def environment_credentials(
    session, acc, ids: list[uuid.UUID], organization_id: uuid.UUID, field: str, current: Set[uuid.UUID] = frozenset()
) -> list[m.Credential]:
    """Credentials whose variables and files go into a job's environment (an inventory source's, a template's
    application credentials): those of source_types.CREDENTIAL_KINDS, of the organization, with use on those not
    already set (current), each once, no variable set by two of them."""
    if len(set(ids)) != len(ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: each credential once")
    creds: list[m.Credential] = []
    seen: dict[str, str] = {}
    with session.no_autoflush:
        for cid in ids:
            c = use_ref(
                session, acc, "credential", cid, field, organization_id, current=cid if cid in current else None
            )
            if c.kind not in source_types.CREDENTIAL_KINDS:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"{field}: {c.name} isn't an {' or '.join(source_types.CREDENTIAL_KINDS)} credential",
                )
            for var in inventories.credential_variables(c):
                if var in seen:
                    raise HTTPException(
                        status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: {seen[var]} and {c.name} both set {var}"
                    )
                seen[var] = c.name
            creds.append(c)
    return creds


def _check_template_refs(session, t: m.Template) -> None:
    """The playbook is in the project's last sync, unless the template has a branch of its own, which
    the project must allow."""
    project = session.get(m.Project, t.project_id)
    if project is not None and (project.kind == "built_in") != (t.built_in is not None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "project_id: the built-in project is only for templates of Glodrik"
        )
    if t.branch is not None and (project is None or not project.allow_branch_override):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "branch: the project doesn't allow a branch per template"
        )
    if "branch" in t.prompts and (project is None or project.kind != "git" or not project.allow_branch_override):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "prompts: a branch at launch needs a git project that allows a branch per template",
        )
    if (
        project is not None
        and project.kind == "git"
        and project.revision
        and t.branch is None
        and t.playbook not in project.playbooks
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "playbook: not found in the project's last sync")
    if t.inventory_id is None:
        # The launch chooses one; webhooks and host requests launch with the template's.
        if "inventory" not in t.prompts:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "inventory_id: required unless the launch prompts for it"
            )
        if t.webhook_enabled or t.host_requests_enabled:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "inventory_id: webhooks and host requests launch with the template's inventory, set one",
            )
    elif missing := jobspec.unknown_delegates(session, t):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"delegate_hosts: no host or group of the inventory: {missing}"
        )


@admin.get("/templates", response_model=list[s.TemplateOut])
def list_templates(
    session: SessionDep,
    acc: AccessDep,
    folder: Annotated[str | None, Query(description='"top" or a folder id')] = None,
    recursive: bool = False,
    q: Annotated[str | None, Query(max_length=200)] = None,
    organization: uuid.UUID | None = None,
    team: uuid.UUID | None = None,
    project: uuid.UUID | None = None,
    built_in: str | None = None,
):
    """Templates, by name. Without filters, all of them.

    folder: only templates in this folder ("top": not in any folder, with
    team: at that team's top level); recursive: also those in its subfolders.
    q: name or playbook contains q, case-insensitive. organization, team: only
    those of the organization's teams or of the team. project: those using the project.
    built_in: only the teams' templates of Glodrik of that kind ("run_commands").
    """
    templates = _templates_in(session, acc, folder, recursive, q, organization, team, project)
    if built_in is not None:
        templates = [t for t in templates if t.built_in == built_in]
    out = _templates_out(session, acc, templates)
    return sorted(out, key=lambda t: ([n.casefold() for n in t.folder_path], t.name.casefold()))


@admin.get("/templates/activity", response_model=list[s.DayFigures])
def templates_activity(
    session: SessionDep,
    acc: AccessDep,
    start: datetime,
    end: datetime,
    tz: str = "UTC",
    folder: Annotated[str | None, Query(description='"top" or a folder id')] = None,
    recursive: bool = False,
    organization: uuid.UUID | None = None,
    team: uuid.UUID | None = None,
):
    """The templates page's run activity: the jobs of the templates the user can see (folder, recursive,
    organization, team: as for the list) between start and end, per day in tz, by how they ended."""
    ids = [t.id for t in _templates_in(session, acc, folder, recursive, None, organization, team, None)]
    return _sync_activity(session, m.Job.kind == "playbook", m.Job.template_id.in_(ids), start=start, end=end, tz=tz)


def _templates_in(
    session,
    acc,
    folder: str | None,
    recursive: bool,
    q: str | None,
    organization: uuid.UUID | None,
    team: uuid.UUID | None,
    project: uuid.UUID | None,
) -> list[m.Template]:
    """The templates matching the list's filters that the user can see."""
    stmt = select(m.Template)
    if project is not None:
        stmt = stmt.where(m.Template.project_id == project)
    if team is not None:
        stmt = stmt.where(m.Template.team_id == team)
    if organization is not None:
        stmt = stmt.where(m.Template.team_id.in_(select(m.Team.id).where(m.Team.organization_id == organization)))
    if folder is not None:
        if folder == "top":
            if not recursive:
                stmt = stmt.where(m.Template.folder_id.is_(None))
        else:
            try:
                fid = uuid.UUID(folder)
            except ValueError:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, 'folder: "top" or a folder id') from None
            get_or_404(session, m.Folder, fid)
            need(acc.folder(fid), VIEW, "folder")
            ids = _subtree(_folders(session), fid) if recursive else {fid}
            stmt = stmt.where(m.Template.folder_id.in_(ids))
    if q:
        like = contains(q)
        stmt = stmt.where(m.Template.name.ilike(like, escape="\\") | m.Template.playbook.ilike(like, escape="\\"))
    return [t for t in session.scalars(stmt) if VIEW in acc.template(t)]


@admin.post("/templates", response_model=s.TemplateOut, status_code=201)
def create_template(body: s.TemplateIn, session: SessionDep, acc: AccessDep):
    """Needs edit on the folder (or the team at its top level) and use on the project and inventory."""
    folder = ref(session, m.Folder, body.folder_id, "folder_id")
    t = m.Template(
        **{
            **body.model_dump(
                exclude={"survey", "survey_source", "vault_credential_ids", "application_credential_ids"}
            ),
            "team_id": _place(session, body.team_id, folder, "folder_id"),
        }
    )
    _set_survey(t, body, body.model_fields_set)
    _need_place(acc, t.team_id, t.folder_id, EDIT)
    _check_template(session, acc, t)
    with session.no_autoflush:
        org = get_or_404(session, m.Team, t.team_id).organization_id
        t.vault_credentials = vault_credentials(session, acc, body.vault_credential_ids, org)
        t.application_credentials = environment_credentials(
            session, acc, body.application_credential_ids, org, "application_credential_ids"
        )
    session.add(t)
    commit(session)
    return _templates_out(session, acc, [t])[0]


@admin.post("/templates/{id}/copy", response_model=s.TemplateOut, status_code=201)
def copy_template(id: uuid.UUID, body: s.TemplateCopyIn, session: SessionDep, request: Request, acc: AccessDep):
    """A new template in the same team with the original's settings (host request settings too), prompts and survey;
    its schedules, grants, notifications and webhook secrets stay its own. Needs view on it and what creating the
    copy needs. The defaults of password questions go along only with edit on it, as a credential's secrets do."""
    t = _template(session, acc, id, VIEW)
    commands.unchangeable(t, "copied")
    copy = _copy_body(t, s.TemplateIn, name=body.name, folder_id=body.folder_id, team_id=t.team_id)
    made = create_template(copy, session, acc)
    # Host request settings aren't secrets: the copy has them too.
    new = get_or_404(session, m.Template, made.id)
    settings = s.HostRequestsIn.model_validate(
        {
            "auth": t.host_request_auth,
            "ca_id": t.host_request_ca_id,
            "match": t.host_request_match,
            "reported_address": t.host_request_reported_address,
        }
    )
    _set_host_requests(session, acc, new, settings)
    if t.survey_secret_defaults and EDIT in acc.template(t):
        key = request.app.state.settings.secret_key
        new.survey_secret_defaults = {
            k: base64.b64encode(crypto.encrypt_value(key, _default_owner(k), new.id, v)).decode()
            for k, v in password_defaults(t, key).items()
        }
    commit(session)
    return _templates_out(session, acc, [new])[0]


def _template(session, acc, id: uuid.UUID, cap: str) -> m.Template:
    t = get_or_404(session, m.Template, id)
    need(acc.template(t), cap, "template")
    return t


@admin.get("/templates/{id}", response_model=s.TemplateOut)
def get_template(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _templates_out(session, acc, [_template(session, acc, id, VIEW)])[0]


# --- variable previews -----------------------

PREVIEW_KEEP = timedelta(days=1)
# A preview no worker started or finished in this time failed (a worker went away with it).
PREVIEW_STALE = timedelta(minutes=10)


def _preview_commit(session, t: m.Template) -> tuple[str | None, str | None, list, str | None]:
    """The commit a launch of the template would run now without syncing: the project's synced commit, or for a
    template's own branch that branch's latest successful sync. (commit, branch, submodules, content commit)."""
    project = t.project
    if project.kind != "git":
        return None, None, [], None
    if t.branch is None:
        if project.revision is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "the project has never been synced")
        return project.revision, project.branch, list(project.submodules), project.content_revision
    last = session.scalars(
        select(m.Job)
        .where(
            m.Job.kind == "project_sync",
            m.Job.project_id == project.id,
            m.Job.project_branch == t.branch,
            m.Job.status == "successful",
            m.Job.project_revision.is_not(None),
        )
        .order_by(m.Job.finished_at.desc())
    ).first()
    if last is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"the template's branch {t.branch} has never been synced: launch it once"
        )
    return last.project_revision, t.branch, list(last.project_submodules), last.project_content_revision


def _preview_out(session, t: m.Template, p: m.VariablePreview) -> s.VariablePreviewOut:
    """With the names of the credentials and gateways its result refers to, and the vault credentials a launch
    gets (jobspec.effective_vaults)."""
    if p.status in ("pending", "running") and datetime.now(UTC) - p.created_at > PREVIEW_STALE:
        p.status, p.error, p.finished_at = "failed", "no worker finished it in time", datetime.now(UTC)
        commit(session)
    out = s.VariablePreviewOut.model_validate(p)
    conn = (p.result or {}).get("connection") or {}
    for kind, model in (("credential", m.Credential), ("gateway", m.Gateway)):
        ref = conn.get(kind)
        if ref and ref.get("id"):
            try:
                found = session.get(model, uuid.UUID(ref["id"]))
            except ValueError:
                found = None
            if found is not None:
                out.refs[ref["id"]] = s.PreviewRef(
                    name=found.name, kind=found.kind if kind == "credential" else "gateway"
                )
    source: dict[uuid.UUID, Literal["template", "team", "organization"]] = {}
    for c in t.vault_credentials:
        source.setdefault(c.id, "template")
    for c in t.team.default_vault_credentials:
        source.setdefault(c.id, "team")
    for c in t.team.organization.default_vault_credentials:
        source.setdefault(c.id, "organization")
    out.vaults = [
        s.PreviewVault(
            vault_id=c.username or "default", credential_id=c.id, name=c.name, kind=c.kind, source=source[c.id]
        )
        for c in jobspec.effective_vaults(list(t.vault_credentials), t.team, t.team.organization)
    ]
    out.survey = t.survey is not None and t.survey_enabled
    return out


@admin.post("/templates/{id}/variable-previews", response_model=s.VariablePreviewOut, status_code=201)
def create_variable_preview(
    id: uuid.UUID,
    body: s.VariablePreviewIn,
    session: SessionDep,
    request: Request,
    found: CurrentSession,
    acc: AccessDep,
):
    """Has a worker work out what the template's playbook gives the host's plays, with Ansible in the template's
    EE and nothing run (scripts/vars_preview.py in the worker). Needs run on the template, as a launch. Poll it
    with GET; it fails at once when no worker can take it."""
    t = _template(session, acc, id, RUN)
    if t.inventory_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "the template has no inventory: its launches choose one")
    if (
        session.scalars(
            select(m.Host.id).where(m.Host.inventory_id == t.inventory_id, m.Host.name == body.host)
        ).first()
        is None
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{body.host} isn't a host of the template's inventory"
        )
    revision, branch, submodules, content = _preview_commit(session, t)
    now = datetime.now(UTC)
    session.execute(sa_delete(m.VariablePreview).where(m.VariablePreview.created_at < now - PREVIEW_KEEP))
    p = m.VariablePreview(
        id=uuid.uuid4(),
        template_id=t.id,
        host=body.host,
        requested_by_id=found.user.id,
        status="pending",
        project_revision=revision,
        project_branch=branch,
        project_submodules=submodules,
        project_content_revision=content,
    )
    session.add(p)
    commit(session)
    state = request.app.state
    dispatch.assign_preview(session, state.valkey, state.keys, p, t.project_id, state.settings.worker_offline_seconds)
    commit(session)
    session.refresh(p)
    return _preview_out(session, t, p)


@admin.get("/templates/{id}/variable-previews/{preview_id}", response_model=s.VariablePreviewOut)
def get_variable_preview(id: uuid.UUID, preview_id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """A preview of the template, for those who may run it."""
    t = _template(session, acc, id, RUN)
    p = session.get(m.VariablePreview, preview_id)
    if p is None or p.template_id != t.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "variable preview not found")
    return _preview_out(session, t, p)


@admin.get("/templates/{id}/history", response_model=s.AuditOut)
def template_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: HistoryTopic | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The template's entries in the audit log, newest first: its changes and its access (topic: only its access,
    schedules or notifications); not its launches (RUN_ACTIONS). For everyone who sees the template."""
    _template(session, acc, id, VIEW)
    return _history(session, _own_and_grants("template", id, topic), limit, offset)


def _own_and_grants(kind: str, id: uuid.UUID, topic: HistoryTopic | None = None, parts: tuple[str, ...] = ()):
    """An object's own entries, those of its parts (rows whose parent it is: an inventory's hosts) and its
    grants; topic: only its grants, schedules or notification subscriptions."""
    A = m.AuditEntry
    child = and_(A.parent_type == kind, A.parent_id == str(id))
    grants = and_(child, A.object_type == "grant")
    if topic:
        return and_(child, A.object_type.in_(TOPICS[topic]))
    return or_(
        and_(A.object_type == kind, A.object_id == str(id)),
        grants,
        *([and_(child, A.object_type.in_(parts))] if parts else []),
    )


@admin.get("/inventories/{id}/history", response_model=s.AuditOut)
def inventory_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: HistoryTopic | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The inventory's configuration entries, newest first: its changes, its hosts', groups' and sources', and its
    access (topic: only its access, its sources' schedules or its notifications); not its sources' syncs. For
    everyone who sees the inventory."""
    _owned(session, acc, "inventory", id, VIEW)
    return _history(
        session,
        _own_and_grants("inventory", id, topic, parts=("host", "inventory_group", "inventory_source")),
        limit,
        offset,
    )


@admin.get("/inventories/{inv_id}/hosts/{id}/history", response_model=s.AuditOut)
def host_history(
    inv_id: uuid.UUID,
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The host's changes, newest first. For everyone who sees its inventory."""
    _in_inventory(session, acc, m.Host, inv_id, id, VIEW)
    A = m.AuditEntry
    return _history(session, and_(A.object_type == "host", A.object_id == str(id)), limit, offset)


@admin.get("/execution-environments/{id}/history", response_model=s.AuditOut)
def environment_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    topic: Literal["access"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The execution environment's changes and its access (topic: only that), newest first. For everyone who
    sees it."""
    _owned(session, acc, "execution_environment", id, VIEW)
    return _history(session, _own_and_grants("execution_environment", id, topic), limit, offset)


@admin.patch("/templates/{id}", response_model=s.TemplateOut)
def update_template(id: uuid.UUID, body: s.TemplatePatch, session: SessionDep, acc: AccessDep):
    """folder_id moves the template into that folder (and its team); folder_id null to its team's top
    level; team_id alone (or with folder_id null) to another team's top level."""
    t = _template(session, acc, id, EDIT)
    before = {f: getattr(t, f) for f in commands.LOCKED_UPDATE}
    old = {
        "project_id": t.project_id,
        "inventory_id": t.inventory_id,
        "credential_id": t.credential_id,
        "execution_environment_id": t.execution_environment_id,
    }
    old_vaults, old_apps = set(t.vault_credential_ids), set(t.application_credential_ids)
    fields = body.model_fields_set
    _no_nulls(
        body,
        "team_id",
        "vault_credential_ids",
        "application_credential_ids",
        "limit",
        "prompts",
        "webhook_enabled",
        "host_requests_enabled",
        "survey_enabled",
        "fact_cache",
        *m.RUN_OPTIONS,
    )
    if "folder_id" in fields or "team_id" in fields:
        folder = ref(session, m.Folder, body.folder_id, "folder_id") if "folder_id" in fields else None
        if "folder_id" not in fields and body.team_id == t.team_id and t.folder_id:
            folder = session.get(m.Folder, t.folder_id)  # team unchanged: stays in its folder
        team_id = _place(
            session, body.team_id if "team_id" in fields else (None if folder else t.team_id), folder, "folder_id"
        )
        if (team_id, folder.id if folder else None) != (t.team_id, t.folder_id):
            _need_place(acc, team_id, folder.id if folder else None, EDIT)  # edit where it goes
        t.team_id, t.folder_id = team_id, folder.id if folder else None
    apply(
        t,
        body,
        skip=("folder_id", "team_id", "survey", "survey_source", "vault_credential_ids", "application_credential_ids"),
    )
    _set_survey(t, body, fields)
    commands.check_change(t, before)
    _check_template(session, acc, t, old)
    with session.no_autoflush:  # a conflicting change reaches the database in commit(), as a 409
        org = get_or_404(session, m.Team, t.team_id).organization_id
        if "vault_credential_ids" in fields:
            t.vault_credentials = vault_credentials(session, acc, body.vault_credential_ids or [], org, old_vaults)
        elif any(c.organization_id != org for c in t.vault_credentials):  # moved to another organization's team
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "vault_credential_ids: not in the template's new organization"
            )
        if "application_credential_ids" in fields:
            t.application_credentials = environment_credentials(
                session, acc, body.application_credential_ids or [], org, "application_credential_ids", old_apps
            )
        elif any(c.organization_id != org for c in t.application_credentials):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "application_credential_ids: not in the template's new organization",
            )
    commit(session)
    return _templates_out(session, acc, [t])[0]


def _survey_problems(e: survey_mod.SurveyError) -> list[dict]:
    return [{"path": p, "message": msg} for p, msg in e.problems]


def _set_survey(t: m.Template, body, fields: set[str]) -> None:
    """The survey in its normal form (or none), and its YAML only together with it."""
    if "survey" in fields:
        if body.survey is None:
            t.survey = None
        else:
            try:
                t.survey = survey_mod.check(body.survey)
            except survey_mod.SurveyError as e:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"survey: {e}") from None
        t.survey_source = body.survey_source if t.survey is not None else None
        _prune_password_defaults(t)
    elif "survey_source" in fields:
        if t.survey is None and body.survey_source:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "survey_source: only with a survey")
        t.survey_source = body.survey_source


def _default_owner(variable: str) -> str:
    return f"survey-default:{variable}"


def password_defaults(t: m.Template, key: bytes) -> dict[str, str]:
    """The defaults of the template's password questions, decrypted; 409 for one that can't be read."""
    out = {}
    for variable, blob in (t.survey_secret_defaults or {}).items():
        try:
            out[variable] = crypto.decrypt_value(key, _default_owner(variable), t.id, base64.b64decode(blob))
        except crypto.DecryptError as e:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"survey: the default of {variable} {e}: set it again"
            ) from None
    return out


def _prune_password_defaults(t: m.Template) -> None:
    """Only password questions of the survey keep a default."""
    asked = {q["variable"] for q in survey_mod.password_questions(t.survey)}
    stored = t.survey_secret_defaults or {}  # None on a template not yet saved
    if set(stored) - asked:
        t.survey_secret_defaults = {k: v for k, v in stored.items() if k in asked}


@admin.patch("/templates/{id}/survey/password-defaults", response_model=s.SurveyPasswordDefaultsOut)
def set_survey_password_defaults(
    id: uuid.UUID, body: s.SurveyPasswordDefaultsIn, session: SessionDep, request: Request, acc: AccessDep
):
    """Defaults of the survey's password questions, encrypted and never shown again: a launch that leaves such a
    question empty gets it, as the person launching doesn't know it. Needs edit on the template."""
    t = _template(session, acc, id, EDIT)
    questions = {q["variable"]: q for q in survey_mod.password_questions(t.survey)}
    stored = dict(t.survey_secret_defaults)
    for variable, value in body.defaults.items():
        if variable not in questions:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"defaults.{variable}: not a password question of the survey"
            )
        if value is None:
            stored.pop(variable, None)
            continue
        if problem := survey_mod.check_password_default(questions[variable], value):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"defaults.{variable}: {problem}")
        blob = crypto.encrypt_value(request.app.state.settings.secret_key, _default_owner(variable), t.id, value)
        stored[variable] = base64.b64encode(blob).decode()
    t.survey_secret_defaults = stored
    commit(session)
    return {"names": sorted(stored)}


@admin.post("/surveys/check", response_model=s.SurveyCheckOut)
def check_survey(body: s.SurveyCheckIn):
    """A survey definition in its normal form, or its problems with their paths: for the template form's
    editor and preview."""
    try:
        return {"survey": survey_mod.check(body.survey), "problems": []}
    except survey_mod.SurveyError as e:
        return {"survey": None, "problems": _survey_problems(e)}


@admin.delete("/templates/{id}", status_code=204)
def delete_template(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    t = _template(session, acc, id, EDIT)
    commands.unchangeable(t, "deleted")
    return delete(session, t)


@admin.post("/templates/{id}/launch", response_model=s.JobOut, status_code=201)
def launch(
    id: uuid.UUID, body: s.LaunchIn, session: SessionDep, request: Request, found: CurrentSession, acc: AccessDep
):
    """Creates a pending job and dispatches it to a worker. Needs run on the template, nothing on the
    inventory, project and credentials behind it; use on what a prompt chooses instead of them."""
    t = _template(session, acc, id, RUN)
    choices = launch_choices(session, acc, t, body.model_dump())
    extra_vars, secrets = launch_vars(t, body.extra_vars, body.survey, request.app.state.settings.secret_key)
    return _start(
        session,
        request.app.state,
        found.user,
        t,
        choices,
        extra_vars=extra_vars,
        secrets=secrets,
        credential_secrets=body.credential_secrets,
    )


@admin.post("/templates/asked-credentials", response_model=list[s.AskedCredential])
def preview_asked_credentials(body: s.AskedPreviewIn, session: SessionDep, acc: AccessDep):
    """The same for a template that isn't saved yet, or with changes that aren't (template_id): for the form's preview
    of the launch. Needs what saving it would: edit on its place, use on a new inventory and credential."""
    t = _template(session, acc, body.template_id, EDIT) if body.template_id else None
    folder = ref(session, m.Folder, body.folder_id, "folder_id")
    team = get_or_404(session, m.Team, _place(session, body.team_id, folder, "folder_id"))
    if t is None or (t.team_id, t.folder_id) != (team.id, body.folder_id):
        _need_place(acc, team.id, body.folder_id, EDIT)
    org = team.organization_id
    use_ref(session, acc, "inventory", body.inventory_id, "inventory_id", org, current=t.inventory_id if t else None)
    _machine_credential(session, acc, body.credential_id, "credential_id", org, t.credential_id if t else None)
    own = session.get(m.Credential, body.credential_id) if body.credential_id else None
    return jobspec.asking_credentials(session, body.inventory_id, _credential_without(team, own))


@admin.post("/templates/{id}/asked-credentials", response_model=list[s.AskedCredential])
def asked_credentials(id: uuid.UUID, body: s.Choices, session: SessionDep, acc: AccessDep):
    """The machine credentials whose secrets a launch with these choices must enter (credential_secrets): those the
    job may use (its inventory's hosts' and groups', and the one for hosts without any) that ask at launch. Needs run
    on the template, as a launch."""
    t = _template(session, acc, id, RUN)
    return _asking(session, t, launch_choices(session, acc, t, body.model_dump()))


def _credential_without(team: m.Team, own: m.Credential | None) -> m.Credential | None:
    """The machine credential for hosts without any: the launch's or the template's own, else the team's or the
    organization's default."""
    return own or team.default_credential or team.organization.default_credential


def _asking(session, t: m.Template, choices: Choices) -> list[m.Credential]:
    """The machine credentials of a launch with choices that ask secrets at launch (jobspec.asking_credentials)."""
    chosen = choices.run_settings.get("credential_id")
    own = session.get(m.Credential, uuid.UUID(chosen)) if chosen else t.credential
    return jobspec.asking_credentials(session, choices.inventory_id, _credential_without(t.team, own))


def _asked_secrets(
    session, t: m.Template, choices: Choices, given: Mapping[uuid.UUID, Mapping[Any, str]] | None
) -> dict[str, dict[str, str]]:
    """What the launch entered for its machine credentials' secrets asked at launch: each of them, nothing else.
    given None: a launch that can't ask (a schedule, a webhook, a host request)."""
    asking = _asking(session, t, choices)
    if given is None:
        if asking:
            names = ", ".join(c.name for c in asking)
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"machine credentials ask for secrets at launch, so launch it by hand: {names}",
            )
        return {}
    wanted = {c.id for c in asking}
    if others := sorted(str(k) for k in given if k not in wanted):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"credential_secrets: not asked for this launch: {', '.join(others)}"
        )
    out, missing = {}, []
    for c in asking:
        values = given.get(c.id) or {}
        if extra := sorted(set(values) - set(c.ask_at_launch)):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"credential_secrets: {c.name} doesn't ask for {', '.join(extra)}",
            )
        if lacking := [f for f in c.ask_at_launch if not values.get(f)]:
            missing.append(f"{c.name} ({', '.join(lacking)})")
        out[str(c.id)] = {f: values[f] for f in c.ask_at_launch if values.get(f)}
    if missing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"credential_secrets: asked at launch: {'; '.join(missing)}"
        )
    return out


# Prompt on launch: each prompt and the launch's field that chooses instead of the template's setting.
PROMPT_FIELDS = {
    "inventory": "inventory_id",
    "credential": "credential_id",
    "vault_credentials": "vault_credential_ids",
    "application_credentials": "application_credential_ids",
    "execution_environment": "execution_environment_id",
    "branch": "branch",
    "limit": "limit",
    "timeout": "timeout_seconds",
    **{option: option for option in m.PROMPTED_OPTIONS},
}


@dataclass
class Choices:
    """What a launch runs, the template's settings or what its prompts chose instead (checked)."""

    inventory_id: uuid.UUID
    execution_environment: m.ExecutionEnvironment
    branch: str | None  # chosen; None: the template's
    limit: str
    run_settings: dict  # the credentials and execution environment chosen (Job.run_settings) and the branch
    timeout_seconds: int
    options: dict  # models.RUN_OPTIONS, the template's or chosen


def launch_choices(session, acc, t: m.Template, given: dict) -> Choices:
    """given: PROMPT_FIELDS' fields (missing or None: the template's). A value other than the template's needs
    its prompt, and use on what it names (the template's own need none). Delegate hosts must be in the inventory."""
    org = t.team.organization_id
    own: dict[str, Any] = {
        "inventory_id": t.inventory_id,
        "credential_id": t.credential_id,
        "vault_credential_ids": t.vault_credential_ids,
        "application_credential_ids": t.application_credential_ids,
        "execution_environment_id": t.effective_execution_environment_id,
        "branch": t.branch,
        "limit": t.limit,
        "timeout_seconds": t.timeout_seconds,
        **{option: getattr(t, option) for option in m.RUN_OPTIONS},
    }
    chosen: dict[str, Any] = {}
    for prompt, field in PROMPT_FIELDS.items():
        value = given.get(field)
        if value is None or (set(value) == set(own[field]) if isinstance(value, list) else value == own[field]):
            continue
        if prompt not in t.prompts:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: the template doesn't prompt for it")
        chosen[field] = value
    settings: dict[str, Any] = {}
    with session.no_autoflush:
        if "inventory_id" in chosen:
            # Run commands: run on the inventory is enough, so operators reach their team's.
            caps = (USE, RUN) if t.built_in else (USE,)
            use_ref(session, acc, "inventory", chosen["inventory_id"], "inventory_id", org, caps=caps)
        if "credential_id" in chosen:
            _machine_credential(session, acc, chosen["credential_id"], "credential_id", org, None)
            settings["credential_id"] = str(chosen["credential_id"])
        if "vault_credential_ids" in chosen:
            vaults = vault_credentials(session, acc, chosen["vault_credential_ids"], org, set(t.vault_credential_ids))
            settings["vault_credential_ids"] = [str(c.id) for c in vaults]
        if "application_credential_ids" in chosen:
            apps = environment_credentials(
                session,
                acc,
                chosen["application_credential_ids"],
                org,
                "application_credential_ids",
                set(t.application_credential_ids),
            )
            settings["application_credential_ids"] = [str(c.id) for c in apps]
        ee, _ = t.effective_environment
        if "execution_environment_id" in chosen:
            ee = use_ref(
                session,
                acc,
                "execution_environment",
                chosen["execution_environment_id"],
                "execution_environment_id",
                org,
            )
            settings["execution_environment_id"] = str(ee.id)
        if ee is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "no execution environment: set the template's, or its team's default"
            )
        if "branch" in chosen:
            if t.project.kind != "git" or not t.project.allow_branch_override:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "branch: the project doesn't allow a branch per template"
                )
            settings["branch"] = chosen["branch"]
    inventory_id = chosen.get("inventory_id", t.inventory_id)
    if inventory_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "inventory_id: the template has none, choose one")
    if inventory_id != t.inventory_id and (missing := jobspec.unknown_delegates(session, t, inventory_id)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"inventory_id: the template's delegate hosts aren't hosts or groups of it: {missing}",
        )
    if disabled := jobspec.unknown_delegates(session, t, inventory_id, active=True):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"delegate_hosts: disabled in the inventory: {disabled}"
        )
    return Choices(
        inventory_id,
        ee,
        chosen.get("branch"),
        chosen.get("limit", t.limit),
        settings,
        chosen.get("timeout_seconds", t.timeout_seconds),
        {option: chosen.get(option, own[option]) for option in m.RUN_OPTIONS},
    )


def launch_vars(t: m.Template, extra_vars: dict, answers: dict, key: bytes) -> tuple[dict, dict]:
    """A launch's extra variables and secret survey answers: the template's, the launch's extra variables (only
    with the template's prompt for them), the survey's answers (checked; password questions left empty get their
    defaults), in that order. A survey that's off isn't asked."""
    values: dict[str, Any] = {}
    secrets: dict[str, str] = {}
    if extra_vars and "extra_vars" not in t.prompts:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "extra_vars: the template doesn't prompt for them")
    if t.survey is not None and t.survey_enabled:
        try:
            values, secrets = survey_mod.answer(t.survey, answers, password_defaults(t, key))
        except survey_mod.SurveyError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"survey: {e}") from None
    elif answers:
        why = "the template's survey is off" if t.survey is not None else "the template has no survey"
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"survey: {why}")
    return {k: v for k, v in {**t.extra_vars, **extra_vars, **values}.items() if k not in secrets}, secrets


@dataclass
class MachineUpdate:
    """What the job of a machine's update has besides a launch's (updates.py): the new version's management EE, the
    worker it mustn't run on, until when it waits, and created, called with the job before it is committed."""

    ee_image: str
    excluded_worker: str | None
    held_until: datetime | None
    created: Callable[[m.Job], None]


def _start(
    session,
    state,
    user: m.User | None,
    t: m.Template,
    choices: Choices,
    extra_vars: dict,
    revision: str | None = None,
    branch: str | None = None,
    submodules: list | None = None,
    content: str | None = None,
    trigger: str = "manual",
    secrets: dict[str, str] | None = None,
    schedule: m.Schedule | None = None,
    webhook: dict | None = None,
    launched_by: str | None = None,
    host_request: dict | None = None,
    credential_secrets: Mapping[uuid.UUID, Mapping[Any, str]] | None = None,
    update: MachineUpdate | None = None,
) -> m.Job:
    """A playbook job. Of the template "Update Glodrik", an update run's first one instead (updates.start), whose
    jobs come here with update. A git project runs revision (from branch, for the record, with its submodules'
    commits) if given. Otherwise,
    with update on launch or a template branch, the job waits for a sync;
    without, it runs the project's latest synced commit. It also waits for the syncs of its inventory's
    sources with update on launch, unless it runs a given commit again.
    A git server's webhook launch (webhook: Job.webhook, a push or pull request) always syncs first, without the
    cache time, to run what was pushed (a relaunch keeps webhook for its variables). Without user (a webhook's job,
    for the template's team), launched_by says what launched it.
    Pending jobs are dispatched (dispatch.py). credential_secrets: what a launch by hand entered for the machine
    credentials that ask at launch (_asked_secrets); the job keeps them until it ends."""
    if t.built_in == commands.UPDATE and update is None:
        return updates.start(
            session, state, t, choices.limit, extra_vars, trigger, user=user, launched_by=launched_by, schedule=schedule
        )
    asked = _asked_secrets(session, t, choices, credential_secrets)
    project = t.project
    sync = None
    again = revision is not None
    submodules = submodules or []
    if project.kind != "git":
        revision = branch = None
    elif revision is None:
        branch = choices.branch or t.branch
        if branch is not None and not project.allow_branch_override:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "the project doesn't allow a branch per template any more: edit the template"
            )
        pushed = trigger == "webhook" and (webhook or {}).get("event") in ("push", "pull_request")
        if branch is not None or project.update_on_launch or pushed:
            cached, sync, _new = _launch_sync(session, project, user, branch, cache=not pushed, launched_by=launched_by)
            if cached is not None:
                revision, submodules, content = cached
        else:
            revision, submodules, content = project.revision, project.submodules, project.content_revision
            if revision is None:
                raise HTTPException(status.HTTP_409_CONFLICT, "the project has never been synced")
        if branch is None:
            branch = project.branch
    inventory_syncs = [] if again else _launch_inventory_syncs(session, choices.inventory_id, user, launched_by)
    waits = sync is not None or bool(inventory_syncs)
    job = m.Job(
        id=uuid.uuid4(),
        template_id=t.id,
        template_name=t.name,
        inventory_id=choices.inventory_id,
        organization_id=t.team.organization_id,
        team_id=t.team_id,
        project_id=project.id,
        project_revision=revision,
        project_branch=branch,
        project_submodules=list(submodules),
        project_content_revision=content,
        sync_job_id=sync.id if sync else None,
        status="waiting" if waits else "pending",
        timeout_seconds=choices.timeout_seconds,
        **choices.options,
        launched_by_id=user.id if user else None,
        launched_by=user.username if user else launched_by,
        limit=choices.limit,
        extra_vars=extra_vars,
        playbook=t.playbook,
        ee_image=choices.execution_environment.image,
        execution_environment_id=choices.execution_environment.id,
        trigger=trigger,
        strict_scope=t.strict_scope,
        fact_cache=t.fact_cache,
        run_settings=choices.run_settings or None,
    )
    if update is not None:
        built_in = t.team.organization.built_in_environment
        job.ee_image, job.execution_environment_id = update.ee_image, built_in.id if built_in else None
        job.excluded_worker, job.held_until = update.excluded_worker, update.held_until
        if update.held_until is not None:
            job.pending_reason = "waits up to 5 minutes for the jobs that use this gateway"
    if schedule is not None:
        job.schedule_id, job.schedule_name = schedule.id, schedule.name
    if webhook is not None:
        job.webhook = webhook
    if host_request is not None:
        job.host_request = host_request
    if secrets:
        job.secret_vars = crypto.encrypt_vars(state.settings.secret_key, job.id, secrets)
        job.secret_var_names = sorted(secrets)
    if asked:
        job.asked_secrets = crypto.encrypt_vars(state.settings.secret_key, job.id, asked, "asked")
    session.add(job)
    session.flush()
    if update is not None:
        update.created(job)
    if inventory_syncs:
        session.execute(
            m.job_inventory_syncs.insert(), [{"job_id": job.id, "sync_job_id": i.id} for i in inventory_syncs]
        )
    commit(session)
    dispatch_now(state, session, job)
    return job


def failed_hosts(session, job: m.Job) -> list[str]:
    """The hosts that failed or were unreachable in a finished job, by name; a conflict if there are none."""
    if job.status not in FINISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "the job hasn't finished yet")
    if (live := _summary(session, job)) is not None:  # not summarized yet
        names = sorted(host for host, h in live.hosts.items() if h.failed or h.unreachable)
    else:
        S = m.JobHostSummary
        names = list(
            session.scalars(
                select(S.host).where(S.job_id == job.id, or_(S.failed > 0, S.unreachable > 0)).order_by(S.host)
            )
        )
    if not names:
        raise HTTPException(status.HTTP_409_CONFLICT, "no host failed or was unreachable in this job")
    return names


@admin.post("/jobs/{id}/relaunch", response_model=s.JobOut, status_code=201)
def relaunch(
    id: uuid.UUID,
    session: SessionDep,
    request: Request,
    found: CurrentSession,
    acc: AccessDep,
    body: s.RelaunchIn | None = None,
):
    """The job's template again, with the job's limit and extra variables, and its own commit (same)
    or what a launch runs now (latest). A sync job syncs the same branch again. hosts failed: only on the hosts
    that failed or were unreachable, as the limit, whether the template prompts for it or not."""
    body = body or s.RelaunchIn()
    job = _job(session, acc, id)
    if body.hosts == "failed" and (job.kind != "playbook" or job.trigger == "cli"):
        raise HTTPException(status.HTTP_409_CONFLICT, "only a template's job can run again on its failed hosts")
    if job.kind == "external":
        raise HTTPException(status.HTTP_409_CONFLICT, "an external run ran elsewhere: Glodrik can't launch it again")
    if job.trigger == "cli":
        raise HTTPException(status.HTTP_409_CONFLICT, "a test run's working copy is gone: run it again with the CLI")
    if job.kind == "library_import":
        raise HTTPException(status.HTTP_409_CONFLICT, "an import runs once: upload or publish the version again")
    if job.kind == "library_sync":
        from .library import sync_remote_source

        if job.library_remote_source_id is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "the remote source no longer exists")
        again = sync_remote_source(job.library_remote_source_id, request, found, session, acc)
        again.trigger = "relaunch"
        commit(session)
        return again
    if job.kind == "inventory_sync":
        src = session.get(m.InventorySource, job.inventory_source_id) if job.inventory_source_id else None
        if src is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "the inventory source no longer exists")
        again = sync_source(src.inventory_id, src.id, session, request, found, acc)
        again.trigger = "relaunch"
        commit(session)
        return again
    if job.kind == "project_sync":
        if job.project_id is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "the project no longer exists")
        project = _owned(session, acc, "project", job.project_id, USE)
        if job.project_branch is None or job.project_branch == project.branch:
            again = sync_project(job.project_id, session, request, found, acc)
            again.trigger = "relaunch"
            commit(session)
            return again
        if not project.allow_branch_override:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "the project syncs another branch now and allows no other: sync the project"
            )
        _, sync, new = _launch_sync(session, project, found.user, job.project_branch)
        if sync is None:  # not reached: the cache time doesn't apply here
            raise HTTPException(status.HTTP_409_CONFLICT, "nothing to sync")
        if new:  # not a sync of that branch that was running already
            sync.trigger = "relaunch"
        commit(session)
        _dispatch(request, session, sync)
        return sync
    t, choices = _relaunch_choices(session, acc, job)
    if body.hosts == "failed":
        choices.limit = ",".join(failed_hosts(session, job))
    elif job.host_request and job.limit:
        choices.limit = job.limit
    revision = None
    if body.revision == "same" and job.project_revision is not None:
        if t.project_id != job.project_id:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "the template uses another project now: launch again with the latest commit"
            )
        revision = job.project_revision
    try:
        secrets = (
            crypto.decrypt_vars(request.app.state.settings.secret_key, job.id, job.secret_vars)
            if job.secret_vars
            else None
        )
    except crypto.DecryptError as e:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"the job's secret survey answers {e}: launch the template anew"
        ) from None
    return _start(
        session,
        request.app.state,
        found.user,
        t,
        choices,
        extra_vars=dict(job.extra_vars),
        secrets=secrets,
        revision=revision,
        branch=job.project_branch if revision else None,
        submodules=job.project_submodules if revision else None,
        content=job.project_content_revision if revision else None,
        trigger="relaunch",
        credential_secrets=body.credential_secrets,
        # A webhook job's variables go along (not its commit's status: that's the first job's).
        webhook={**job.webhook, "status": None, "status_error": None} if job.webhook else None,
        # A host request's job connects where the host was then.
        host_request=job.host_request,
    )


def _relaunch_choices(session, acc, job: m.Job) -> tuple[m.Template, Choices]:
    """A relaunch's template (run on it is needed) and what the job was launched with, checked again."""
    if job.template_id is None or (t := session.get(m.Template, job.template_id)) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "the template no longer exists")
    need(acc.template(t), RUN, "template")
    rs = job.run_settings or {}
    try:
        choices = launch_choices(
            session,
            acc,
            t,
            {
                **s.Choices.model_validate({k: v for k, v in rs.items() if k != "branch"}).model_dump(),
                "inventory_id": job.inventory_id,
                # With a default, the job's own choice only: the default may be another by now.
                "execution_environment_id": job.execution_environment_id
                if t.execution_environment_id is not None
                else rs.get("execution_environment_id"),
                "branch": rs.get("branch"),
                # A host request's limit is its host, set below whether the template prompts for a limit or not.
                "limit": t.limit if job.host_request else job.limit,
                "timeout_seconds": job.timeout_seconds,
                **{option: getattr(job, option) for option in m.PROMPTED_OPTIONS},
            },
        )
    except HTTPException as e:
        if e.status_code != status.HTTP_422_UNPROCESSABLE_CONTENT:
            raise
        raise HTTPException(status.HTTP_409_CONFLICT, f"{e.detail}: launch the template anew") from None
    return t, choices


@admin.get("/jobs/{id}/asked-credentials", response_model=list[s.AskedCredential])
def relaunch_asked_credentials(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The machine credentials whose secrets a relaunch of the template's job must enter (credential_secrets), as for
    a launch: they're never kept after a job."""
    job = _job(session, acc, id)
    if job.kind != "playbook" or job.trigger == "cli":
        return []
    t, choices = _relaunch_choices(session, acc, job)
    return _asking(session, t, choices)


@admin.post("/jobs/{id}/cancel", response_model=s.JobOut)
def cancel_job(id: uuid.UUID, session: SessionDep, request: Request, found: CurrentSession, acc: AccessDep):
    """Waiting and pending jobs are canceled at once, a sync with the jobs waiting for it; a running job's
    worker stops it and reports "canceled" (lifecycle.cancel). Needs run on the template, use on a sync's
    project or inventory."""
    job = _job(session, acc, id)
    if job.trigger == "cli":  # a test run: whoever started it, or a tester of its team
        if job.launched_by_id != found.user.id and (job.team_id is None or TEST not in acc.team(job.team_id)):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed: needs test on the team")
    else:
        need(acc.job(job), USE if job.kind in SYNC_KINDS else RUN, "job")
    if job.kind == "external":
        where = (job.external or {}).get("controller") or "the controller"
        raise HTTPException(status.HTTP_409_CONFLICT, f"an external run is stopped where it runs ({where})")
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).one()
    if job.status in FINISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is already {job.status}")
    done = lifecycle.cancel(session, job, found.user.username)
    commit(session)
    lifecycle.publish(request.app.state.valkey, request.app.state.keys, done)
    return job


@admin.get("/jobs", response_model=list[s.JobOut])
def list_jobs(
    session: SessionDep,
    acc: AccessDep,
    organization: uuid.UUID | None = None,
    team: uuid.UUID | None = None,
    project: uuid.UUID | None = None,
):
    """The newest 200 the user can see; organization, team: only those of the organization or the team;
    project: the project's syncs and the jobs that ran it."""
    stmt = _owned_filter(select(m.Job), m.Job, organization, team).where(acc.job_condition())
    if project is not None:
        stmt = stmt.where(m.Job.project_id == project)
    return session.scalars(
        stmt.options(selectinload(m.Job.inventory_syncs)).order_by(m.Job.created_at.desc()).limit(200)
    ).all()


# The job runs list's status filter: its values and the job statuses they stand for.
RUN_STATUSES = {
    "successful": ("successful",),
    "failed": ("failed",),
    "error": ("error",),
    "canceled": ("canceled",),
    "running": ("running",),
    "queued": ("pending", "waiting"),
}
RUN_TRIGGERS = ("manual", "relaunch", "webhook", "host_request", "launch", "project", "schedule", "external", "cli")
MAX_EXPORT = 10000


class RunFilter:
    """The job runs list's filters, shared with its CSV export: project (its syncs and the jobs that ran it),
    a place (team, folder "top" or an id, recursive: as for the templates list), a period of creation, status
    (RUN_STATUSES), template ("sync": syncs, "playbook": playbook jobs, "external": external runs), inventory, trigger,
    q (the template, playbook, who
    launched it or #number), id (just those jobs). A job's place is its template's now; syncs and jobs whose
    template is gone are at their team's top level. resolve() before where() when there's a folder."""

    def __init__(
        self,
        project: uuid.UUID | None = None,
        organization: uuid.UUID | None = None,
        credential: Annotated[uuid.UUID | None, Query(description="jobs given this credential")] = None,
        environment: Annotated[uuid.UUID | None, Query(description="jobs run in this execution environment")] = None,
        notifier: Annotated[uuid.UUID | None, Query(description="jobs that ran with this notifier attached")] = None,
        in_inventory: Annotated[
            uuid.UUID | None, Query(description="jobs on this inventory and its source syncs")
        ] = None,
        team: uuid.UUID | None = None,
        folder: Annotated[str | None, Query(description='"top" or a folder id')] = None,
        recursive: bool = True,
        start: datetime | None = None,
        end: datetime | None = None,
        status: Annotated[list[str] | None, Query()] = None,
        template: Annotated[list[str] | None, Query()] = None,
        inventory: Annotated[list[uuid.UUID] | None, Query()] = None,
        trigger: Annotated[list[str] | None, Query()] = None,
        q: Annotated[str | None, Query(max_length=200)] = None,
        id: Annotated[list[uuid.UUID] | None, Query(max_length=1000)] = None,
        sort: Annotated[str, Query(pattern="^(job|status|inventory|started|duration|hosts|trigger)$")] = "started",
        dir: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    ) -> None:
        for value, allowed, name in ((status, RUN_STATUSES, "status"), (trigger, RUN_TRIGGERS, "trigger")):
            if bad := [v for v in value or [] if v not in allowed]:
                raise HTTPException(status_code=422, detail=f"{name}: one of {list(allowed)}, not {bad[0]!r}")
        templates = []
        for v in template or []:
            if v not in ("sync", "playbook", "external"):
                try:
                    templates.append(uuid.UUID(v))
                except ValueError:
                    raise HTTPException(
                        status_code=422, detail=f"template: an id, sync, playbook or external, not {v!r}"
                    ) from None
        self.project, self.organization, self.start, self.end = project, organization, start, end
        self.status, self.trigger, self.q, self.ids = status, trigger, (q or "").strip(), id
        self.sort, self.dir = sort, dir
        self.templates, self.syncs = templates, "sync" in (template or [])
        self.external = "external" in (template or [])
        self.playbooks = "playbook" in (template or [])
        self.inventory, self.credential, self.environment, self.notifier = inventory, credential, environment, notifier
        self.in_inventory = in_inventory
        self.team, self.folder, self.recursive = team, folder, recursive
        self.folder_ids: set[uuid.UUID] | None = None

    def resolve(self, session, acc) -> RunFilter:
        """Checks the credential, the environment, the notifier and the folder, and takes the folder's subfolders
        (if recursive)."""
        if self.credential is not None:
            _owned(session, acc, "credential", self.credential, VIEW)
        if self.environment is not None:
            _owned(session, acc, "execution_environment", self.environment, VIEW)
        if self.notifier is not None:
            _owned(session, acc, "notifier", self.notifier, VIEW)
        if self.folder is not None and self.folder != "top":
            try:
                fid = uuid.UUID(self.folder)
            except ValueError:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, 'folder: "top" or a folder id') from None
            get_or_404(session, m.Folder, fid)
            need(acc.folder(fid), VIEW, "folder")
            self.folder_ids = _subtree(_folders(session), fid) if self.recursive else {fid}
        return self

    def place(self) -> RunFilter:
        """The same filter without the status, template, inventory, trigger and search: what the place holds."""
        out = RunFilter(
            project=self.project,
            organization=self.organization,
            credential=self.credential,
            environment=self.environment,
            notifier=self.notifier,
            in_inventory=self.in_inventory,
            team=self.team,
            folder=self.folder,
            recursive=self.recursive,
            start=self.start,
            end=self.end,
        )
        out.folder_ids = self.folder_ids
        return out

    def where(self, acc, with_status: bool = True, with_place: bool = True) -> list:
        J = m.Job
        conds = [acc.job_condition()]
        if self.project is not None:
            conds.append(J.project_id == self.project)
        if self.credential is not None:
            given = m.job_credentials.c
            conds.append(J.id.in_(select(given.job_id).where(given.credential_id == self.credential)))
        if self.environment is not None:
            conds.append(J.execution_environment_id == self.environment)
        if self.in_inventory is not None:
            conds.append(J.inventory_id == self.in_inventory)
        if self.notifier is not None:
            # Attached while it ran; jobs from before job_notifiers: those it sent something about.
            attached, N = m.job_notifiers.c, m.Notification
            conds.append(
                or_(
                    J.id.in_(select(attached.job_id).where(attached.notifier_id == self.notifier)),
                    J.id.in_(select(N.job_id).where(N.notifier_id == self.notifier, N.job_id.is_not(None))),
                )
            )
        if with_place and self.team is not None:
            conds.append(func.coalesce(_job_template(m.Template.team_id), J.team_id) == self.team)
        if with_place and self.folder is not None:
            if self.folder != "top":
                assert self.folder_ids is not None, "resolve() first"  # noqa: S101
                conds.append(_job_template(m.Template.folder_id).in_(self.folder_ids))
            elif not self.recursive:
                conds.append(_job_template(m.Template.folder_id).is_(None))
        if self.organization is not None:
            conds.append(J.organization_id == self.organization)
        if self.start is not None:
            conds.append(J.created_at >= self.start)
        if self.end is not None:
            conds.append(J.created_at < self.end)
        if with_status and self.status:
            conds.append(J.status.in_([x for v in self.status for x in RUN_STATUSES[v]]))
        if self.templates or self.syncs or self.external or self.playbooks:
            conds.append(
                or_(
                    J.template_id.in_(self.templates) if self.templates else false(),
                    J.kind.in_(SYNC_KINDS) if self.syncs else false(),
                    J.kind == "playbook" if self.playbooks else false(),
                    J.kind == "external" if self.external else false(),
                )
            )
        if self.inventory:
            conds.append(J.inventory_id.in_(self.inventory))
        if self.trigger:
            conds.append(J.trigger.in_(self.trigger))
        if self.ids:
            conds.append(J.id.in_(self.ids))
        if self.q:
            like = contains(self.q)
            match: list[ColumnElement[bool]] = [
                J.template_name.ilike(like, escape="\\"),
                J.playbook.ilike(like, escape="\\"),
                J.launched_by.ilike(like, escape="\\"),
            ]
            if (n := self.q.removeprefix("#")).isdigit() and len(n) < 19:
                match.append(J.number == int(n))
            conds.append(or_(*match))
        return conds

    def order(self) -> list:
        """By a column of the list (sort, dir); ties and the default newest first. Status in the filter's
        order, hosts by how many failed or were unreachable."""
        J, H = m.Job, m.JobHostSummary
        statuses = [x for v in RUN_STATUSES.values() for x in v]
        column = {
            "job": func.lower(J.template_name),
            "status": case(*((J.status == x, i) for i, x in enumerate(statuses)), else_=len(statuses)),
            "inventory": select(func.lower(m.Inventory.name))
            .where(m.Inventory.id == J.inventory_id)
            .correlate(J)
            .scalar_subquery(),
            "started": J.created_at,
            "duration": func.coalesce(J.finished_at, func.now()) - J.started_at,
            "hosts": select(func.count())
            .where(H.job_id == J.id, or_(H.failed > 0, H.unreachable > 0))
            .correlate(J)
            .scalar_subquery(),
            "trigger": J.trigger,
        }[self.sort]
        first = (column.asc() if self.dir == "asc" else column.desc()).nulls_last()
        return (
            [first, J.created_at.desc(), J.number.desc()]
            if self.sort != "started"
            else [first, getattr(J.number, self.dir)()]
        )


RunFilterDep = Annotated[RunFilter, Depends()]


def _job_template(column):
    """A column of the job's template as it is now (null for syncs and jobs whose template is gone)."""
    return select(column).where(m.Template.id == m.Job.template_id).correlate(m.Job).scalar_subquery()


def _host_outcomes(session, jobs: Sequence[m.Job]) -> dict[uuid.UUID, s.HostOutcomes]:
    """Each playbook job's hosts by worst result: stored summaries, or computed from the events of jobs not
    summarized yet (running ones included)."""

    def outcome(failed, unreachable, changed) -> str:
        return "failed" if failed else "unreachable" if unreachable else "changed" if changed else "ok"

    out: dict[uuid.UUID, s.HostOutcomes] = {}
    counted: dict[uuid.UUID, dict[str, int]] = {}
    jobs = [j for j in jobs if j.kind in ("playbook", "external")]  # a sync's hosts are the worker's own localhost
    stored = [j.id for j in jobs if j.summarized_at is not None]
    if stored:
        H = m.JobHostSummary
        worst = case(
            (H.failed > 0, "failed"), (H.unreachable > 0, "unreachable"), (H.changed > 0, "changed"), else_="ok"
        )
        for job_id, w, n in session.execute(
            select(H.job_id, worst, func.count()).where(H.job_id.in_(stored)).group_by(H.job_id, worst)
        ):
            counted.setdefault(job_id, dict.fromkeys(("ok", "changed", "failed", "unreachable"), 0))[w] += n
    for j in jobs:
        if j.summarized_at is None and j.kind in ("playbook", "external") and j.started_at is not None:
            per = counted.setdefault(j.id, dict.fromkeys(("ok", "changed", "failed", "unreachable"), 0))
            for h in summaries.compute(session, j.id).hosts.values():
                per[outcome(h.failed, h.unreachable, h.changed)] += 1
    for j in jobs:
        known = counted.get(j.id)
        if known is None and not j.scope:
            continue
        per = known or dict.fromkeys(("ok", "changed", "failed", "unreachable"), 0)
        processed = sum(per.values())
        out[j.id] = s.HostOutcomes(total=max(len(j.scope or []), processed), processed=processed, **per)
    return out


def _runs(session, jobs: Sequence[m.Job]) -> list[s.JobRunOut]:
    inventories = (
        dict(
            session.execute(
                select(m.Inventory.id, m.Inventory.name).where(
                    m.Inventory.id.in_({j.inventory_id for j in jobs if j.inventory_id})
                )
            ).all()
        )
        if jobs
        else {}
    )
    hosts = _host_outcomes(session, jobs)
    return [
        s.JobRunOut.model_validate(
            {
                **s.JobOut.model_validate(j).model_dump(),
                "inventory_name": inventories.get(j.inventory_id),
                "hosts": hosts.get(j.id),
            }
        )
        for j in jobs
    ]


@admin.get("/job-runs", response_model=s.JobRunsOut)
def job_runs(
    session: SessionDep,
    acc: AccessDep,
    f: RunFilterDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Job runs the user can see, filtered (RunFilter), a page at a time, with their host outcomes, how many
    match per status, and the templates and inventories to filter by."""
    J = m.Job
    conds = f.resolve(session, acc).where(acc)
    total = session.scalar(select(func.count()).select_from(J).where(*conds)) or 0
    jobs = session.scalars(select(J).where(*conds).order_by(*f.order()).limit(limit).offset(offset)).all()
    by_status = dict(
        session.execute(select(J.status, func.count()).where(*f.where(acc, with_status=False)).group_by(J.status)).all()
    )
    statuses = {k: sum(by_status.get(x, 0) for x in v) for k, v in RUN_STATUSES.items()}
    # Choices: what ran in the scope and period, whatever the other filters.
    scope = f.place().where(acc)

    def names(model, col):
        return [
            s.Named(id=i, name=n)
            for i, n in session.execute(
                select(model.id, model.name)
                .where(model.id.in_(select(col).where(*scope).distinct()))
                .order_by(model.name)
            )
        ]

    return s.JobRunsOut(
        total=total,
        items=_runs(session, jobs),
        statuses=statuses,
        templates=names(m.Template, J.template_id),
        inventories=names(m.Inventory, J.inventory_id),
    )


# --- overview -------------------------------------------------------------------------
# One request for the Overview page: the period's playbook jobs and those before,
# per day, what runs now, what needs attention, the latest runs, and how syncs stand.

ACTIVE = ("waiting", "pending", "running")
OVERVIEW_ATTENTION = 8


def _overview_figures(session, conds, start: datetime, end: datetime) -> s.OverviewFigures:
    J = m.Job
    took, done = func.extract("epoch", J.finished_at - J.started_at), J.finished_at.is_not(None)
    ok, bad, err, gone, median, p95 = session.execute(
        select(
            func.count().filter(J.status == "successful"),
            func.count().filter(J.status == "failed"),
            func.count().filter(J.status == "error"),
            func.count().filter(J.status == "canceled"),
            func.percentile_cont(0.5).within_group(took).filter(done),
            func.percentile_cont(0.95).within_group(took).filter(done),
        ).where(*conds, J.created_at >= start, J.created_at < end)
    ).one()
    return s.OverviewFigures(
        completed=ok + bad + err + gone,
        successful=ok,
        failed=bad,
        error=err,
        canceled=gone,
        median_duration=median,
        p95_duration=p95,
    )


def _sync_state(status: str | None, synced_at) -> str:
    if status in ACTIVE:
        return "syncing"
    if status in ("failed", "error"):
        return "failed"
    return "synced" if synced_at is not None or status == "successful" else "never"


def _first_failure(session, job: m.Job) -> str:
    """The first failed task and on how many hosts, else the job's error."""
    t = session.scalars(
        select(m.JobTaskStat)
        .where(m.JobTaskStat.job_id == job.id, m.JobTaskStat.failed > 0)
        .order_by(m.JobTaskStat.started_at, m.JobTaskStat.id)
        .limit(1)
    ).first()
    if t is not None:
        return f"{t.task or t.action or 'A task'} failed on {t.failed} host{'' if t.failed == 1 else 's'}"
    if job.error:
        return job.error.splitlines()[0][:200]
    return "Failed" if job.status == "failed" else "Couldn't run"


def _attention(session, acc, organization: uuid.UUID, since: datetime) -> list[s.AttentionItem]:
    J, out = m.Job, []
    # Templates whose latest finished job (since the period's start) failed.
    latest = (
        select(J.template_id, func.max(J.created_at).label("at"))
        .where(
            J.organization_id == organization,
            J.kind == "playbook",
            J.template_id.is_not(None),
            J.status.in_(("successful", "failed", "error", "canceled")),
            J.created_at >= since,
        )
        .group_by(J.template_id)
        .subquery()
    )
    jobs = session.scalars(
        select(J)
        .join(latest, (J.template_id == latest.c.template_id) & (J.created_at == latest.c.at))
        .where(J.status.in_(("failed", "error")))
    ).all()
    for job in jobs:
        t = session.get(m.Template, job.template_id)
        if t is None or VIEW not in acc.template(t):
            continue
        inv = session.get(m.Inventory, job.inventory_id) if job.inventory_id else None
        out.append(
            s.AttentionItem(
                kind="template",
                id=t.id,
                name=t.name,
                job_id=job.id,
                at=job.finished_at or job.created_at,
                context=" · ".join(x for x in (f"Job #{job.number}", inv.name if inv else None) if x),
                detail=_first_failure(session, job),
            )
        )
    for p in session.scalars(
        select(m.Project).where(
            m.Project.organization_id == organization, m.Project.sync_status.in_(("failed", "error"))
        )
    ):
        caps = acc.owned("project", p)
        if VIEW in caps:
            job = session.get(J, p.sync_job_id) if p.sync_job_id else None
            out.append(
                s.AttentionItem(
                    kind="project",
                    id=p.id,
                    name=p.name,
                    context="Project sync",
                    job_id=p.sync_job_id,
                    at=(job.finished_at or job.created_at) if job else p.created_at,
                    detail=(p.sync_error or "The last sync failed").splitlines()[0][:200],
                    can_retry=USE in caps,
                )
            )
    for src, inv in session.execute(
        select(m.InventorySource, m.Inventory)
        .join(m.Inventory)
        .where(m.Inventory.organization_id == organization, m.InventorySource.sync_status.in_(("failed", "error")))
    ):
        caps = acc.owned("inventory", inv)
        if VIEW in caps:
            job = session.get(J, src.sync_job_id) if src.sync_job_id else None
            out.append(
                s.AttentionItem(
                    kind="inventory_source",
                    id=src.id,
                    name=src.name,
                    inventory_id=inv.id,
                    context=f"Inventory source · {inv.name}",
                    job_id=src.sync_job_id,
                    at=(job.finished_at or job.created_at) if job else src.created_at,
                    detail=(src.sync_error or "The last sync failed").splitlines()[0][:200],
                    can_retry=USE in caps,
                )
            )
    for sch in session.scalars(
        select(m.Schedule).where(
            m.Schedule.organization_id == organization, m.Schedule.enabled, m.Schedule.last_error.is_not(None)
        )
    ):
        kind, obj = _schedule_target(session, sch)
        if obj is not None and VIEW in _target_caps(acc, session, kind, obj):
            out.append(
                s.AttentionItem(
                    kind="schedule",
                    id=sch.id,
                    name=sch.name,
                    context=f"Schedule · {obj.name}",
                    at=sch.last_run_at or sch.created_at,
                    detail=sch.last_error.splitlines()[0][:200],
                )
            )
    return sorted(out, key=lambda x: x.at, reverse=True)


@admin.get("/overview", response_model=s.OverviewOut)
def overview(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID, start: datetime, end: datetime, tz: str = "UTC"
):
    """The organization's automation between start and end, for the Overview page: its playbook jobs (and those
    of the period as long before), per day in tz; the jobs running and waiting now; what needs attention; the
    latest finished jobs; how its projects' and inventory sources' syncs stand. Only what the user sees."""
    J = m.Job
    conds = [
        J.organization_id == organization,
        J.kind == "playbook",
        J.trigger != "cli",
        acc.job_condition(),
    ]  # not test runs
    days = _sync_activity(session, *conds, start=start, end=end, tz=tz, durations=True)
    current = _overview_figures(session, conds, start, end)
    previous = _overview_figures(session, conds, start - (end - start), start)
    visible = [J.organization_id == organization, acc.job_condition()]
    active_q = select(J).where(*visible, J.status.in_(ACTIVE))
    active_total, active_running = session.execute(
        select(func.count(), func.count().filter(J.status == "running")).where(*visible, J.status.in_(ACTIVE))
    ).one()
    active = session.scalars(active_q.order_by(J.status != "running", J.created_at.desc()).limit(6)).all()
    recent = session.scalars(
        select(J)
        .where(*conds, J.status.in_(("successful", "failed", "error", "canceled")))
        .order_by(J.created_at.desc())
        .limit(6)
    ).all()
    projects = dict.fromkeys(("synced", "syncing", "failed", "never", "local"), 0)
    for p in _list_owned(session, acc, "project", organization, None):
        projects["local" if p.kind in ("local", "built_in") else _sync_state(p.sync_status, p.synced_at)] += 1
    sources = dict.fromkeys(("synced", "syncing", "failed", "never", "static"), 0)
    for inv in _list_owned(session, acc, "inventory", organization, None):
        srcs = session.scalars(select(m.InventorySource).where(m.InventorySource.inventory_id == inv.id)).all()
        if not srcs:
            sources["static"] += 1
        for src in srcs:
            sources[_sync_state(src.sync_status, src.synced_at)] += 1
    attention = _attention(session, acc, organization, start)
    return s.OverviewOut(
        current=current,
        previous=previous,
        days=days,
        active=_runs(session, active),
        active_total=active_total,
        active_running=active_running,
        attention=attention[:OVERVIEW_ATTENTION],
        attention_total=len(attention),
        recent=_runs(session, recent),
        projects=projects,
        sources=sources,
    )


@admin.get("/job-runs/export")
def export_job_runs(session: SessionDep, acc: AccessDep, f: RunFilterDep):
    """The matching job runs as CSV (at most MAX_EXPORT, in the list's order)."""
    jobs = session.scalars(
        select(m.Job).where(*f.resolve(session, acc).where(acc)).order_by(*f.order()).limit(MAX_EXPORT)
    ).all()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        [
            "number",
            "id",
            "kind",
            "template",
            "playbook",
            "status",
            "inventory",
            "trigger",
            "launched_by",
            "branch",
            "commit",
            "created_at",
            "started_at",
            "finished_at",
            "duration_seconds",
            "hosts",
            "hosts_ok",
            "hosts_changed",
            "hosts_failed",
            "hosts_unreachable",
        ]
    )
    for r in _runs(session, jobs):
        took = (r.finished_at - r.started_at).total_seconds() if r.started_at and r.finished_at else None
        h = r.hosts
        w.writerow(
            [
                r.number,
                r.id,
                r.kind,
                r.template_name,
                r.playbook or "",
                r.status,
                r.inventory_name or "",
                r.trigger,
                r.launched_by or "",
                r.project_branch or "",
                r.project_revision or "",
                r.created_at.isoformat(),
                r.started_at.isoformat() if r.started_at else "",
                r.finished_at.isoformat() if r.finished_at else "",
                f"{took:.1f}" if took is not None else "",
                *([h.total, h.ok, h.changed, h.failed, h.unreachable] if h else [""] * 5),
            ]
        )
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="job-runs.csv"'},
    )


@admin.get("/job-runs/activity", response_model=list[s.DayFigures])
def job_runs_activity(
    session: SessionDep, acc: AccessDep, f: RunFilterDep, start: datetime, end: datetime, tz: str = "UTC"
):
    """The matching job runs (RunFilter, but the period) between start and end, per day in tz: how they ended
    and the durations of the finished ones."""
    conds = f.resolve(session, acc).where(acc)
    return _sync_activity(session, *conds, start=start, end=end, tz=tz, durations=True)


@admin.get("/job-runs/places", response_model=list[s.JobPlaceCount])
def job_runs_places(session: SessionDep, acc: AccessDep, f: RunFilterDep):
    """How many of the matching job runs (RunFilter, but the place) are in each team's top level and each
    folder, by their templates' places now; jobs of no team (an organization's syncs) have none."""
    J, T = m.Job, m.Template
    team = func.coalesce(T.team_id, J.team_id)
    rows = session.execute(
        select(team, T.folder_id, func.count())
        .select_from(J)
        .outerjoin(T, T.id == J.template_id)
        .where(*f.resolve(session, acc).where(acc, with_place=False))
        .group_by(team, T.folder_id)
    )
    return [s.JobPlaceCount(team_id=t, folder_id=fo, count=n) for t, fo, n in rows]


def _job(session, acc, id: uuid.UUID) -> m.Job:
    """A job the user can see: its output, results and statistics come with it."""
    job = get_or_404(session, m.Job, id)
    need(acc.job(job), VIEW, "job")
    return job


@admin.get("/jobs/compare")
def compare_jobs(a: uuid.UUID, b: uuid.UUID, session: SessionDep, acc: AccessDep) -> dict:
    """Two runs' results by task and host, and how they were launched differently (compare.py)."""
    return compare.compare(session, _job(session, acc, a), _job(session, acc, b))


@admin.get("/jobs/{id}/previous")
def previous_job(id: uuid.UUID, session: SessionDep, acc: AccessDep) -> dict | None:
    """The finished run of the same template before this one, to compare with; none: null."""
    job = _job(session, acc, id)
    if job.template_id is None:
        return None
    prev = session.scalars(
        select(m.Job)
        .where(
            m.Job.template_id == job.template_id,
            m.Job.kind == job.kind,
            m.Job.status.in_(FINISHED),
            m.Job.created_at < job.created_at,
        )
        .order_by(m.Job.created_at.desc())
        .limit(1)
    ).first()
    return {"id": str(prev.id), "number": prev.number} if prev is not None and VIEW in acc.job(prev) else None


@admin.get("/jobs/{id}", response_model=s.JobOut)
def get_job(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    job = _job(session, acc, id)
    if job.trigger == "webhook" and job.kind == "playbook":
        job.commit_status = session.scalars(
            select(m.CommitStatus)
            .where(m.CommitStatus.job_id == job.id, m.CommitStatus.status != "replaced")
            .order_by(m.CommitStatus.created_at.desc())
        ).first()
    return job


FINISHED = ("successful", "failed", "error", "canceled")


# Headers that stay in filtered output, so it still reads like Ansible's.
FRAME_EVENTS = ("playbook_on_start", "playbook_on_play_start", "playbook_on_stats")


class EventFilter:
    """Filters for job output: ?host=web1&status=failed&status=unreachable&task=deploy.

    Matching results are kept, and so are the task headers of the tasks they
    belong to and the play headers and recap, so the output keeps its shape.
    """

    def __init__(
        self,
        host: Annotated[str | None, Query(max_length=253)] = None,
        status: Annotated[list[s.EventStatus] | None, Query()] = None,
        task: Annotated[str | None, Query(max_length=200)] = None,
        task_uuid: Annotated[str | None, Query(max_length=64)] = None,
    ) -> None:
        self.host, self.status, self.task, self.task_uuid = host, status, task, task_uuid

    def __bool__(self) -> bool:
        return bool(self.host or self.status or self.task or self.task_uuid)

    def where(self, job_id: uuid.UUID):
        e = m.JobEvent
        if not self:
            return e.job_id == job_id
        match = [e.job_id == job_id]
        if self.host:
            match.append(e.host == self.host)
        if self.status:
            match.append(e.status.in_(self.status))
        if self.task:
            match.append(e.task.ilike(contains(self.task), escape="\\"))
        if self.task_uuid:  # one task, as compare names it
            match.append(e.task_uuid == self.task_uuid)
        matching_tasks = select(e.task_uuid).where(*match, e.task_uuid.is_not(None))
        return and_(
            e.job_id == job_id,
            or_(
                and_(*match),
                and_(e.event == "playbook_on_task_start", e.task_uuid.in_(matching_tasks)),
                e.event.in_(FRAME_EVENTS),
            ),
        )


EventFilterDep = Annotated[EventFilter, Depends()]


@admin.get("/jobs/{id}/events", response_model=list[s.JobEventOut])
def list_events(
    id: uuid.UUID,
    session: SessionDep,
    filters: EventFilterDep,
    acc: AccessDep,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
):
    _job(session, acc, id)
    return session.scalars(
        select(m.JobEvent)
        .where(filters.where(id), m.JobEvent.counter > after)
        .order_by(m.JobEvent.counter)
        .limit(limit)
    ).all()


def _summary(session, job: m.Job):
    """Stored summaries of a summarized job, computed from its events otherwise."""
    if job.summarized_at is not None:
        return None
    return summaries.compute(session, job.id)


@admin.get("/jobs/{id}/hosts", response_model=list[s.JobHostOut])
def job_hosts(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Results per host, as in the recap. Live while the job runs."""
    job = _job(session, acc, id)
    if (live := _summary(session, job)) is not None:
        return [s.JobHostOut(host=host, **vars(h), duration=h.duration) for host, h in sorted(live.hosts.items())]
    return session.scalars(
        select(m.JobHostSummary).where(m.JobHostSummary.job_id == id).order_by(m.JobHostSummary.host)
    ).all()


@admin.get("/jobs/{id}/tasks", response_model=list[s.JobTaskOut])
def job_tasks(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Results and durations per task, in the order the tasks started. Live while the job runs."""
    job = _job(session, acc, id)
    if (live := _summary(session, job)) is not None:
        return [s.JobTaskOut(**{**vars(t), "hosts": len(t.hosts)}) for t in live.tasks]
    return session.scalars(
        select(m.JobTaskStat)
        .where(m.JobTaskStat.job_id == id)
        .order_by(m.JobTaskStat.started_at.nulls_last(), m.JobTaskStat.id)
    ).all()


@admin.get("/jobs/{id}/events/stream")
def stream_events(
    id: uuid.UUID,
    request: Request,
    session: SessionDep,
    filters: EventFilterDep,
    acc: AccessDep,
    last_event_id: Annotated[int | None, Header()] = None,
    after: Annotated[int, Query(ge=0)] = 0,
):
    """Server-sent events: stored events as they arrive, then "end" with the job's status.

    Reads from PostgreSQL, so it works with any number of API instances.
    Resumes after Last-Event-ID (the event counter) on reconnect. Takes the
    same filters as the event list.
    """
    _job(session, acc, id)
    sessions = request.app.state.sessions
    start = last_event_id if last_event_id is not None else after

    def generate():
        last, idle, deadline = start, 0.0, None
        while True:
            with sessions() as db:
                events = db.scalars(
                    select(m.JobEvent)
                    .where(filters.where(id), m.JobEvent.counter > last)
                    .order_by(m.JobEvent.counter)
                    .limit(500)
                ).all()
                job = db.get(m.Job, id)
                stored = db.scalar(select(func.count()).select_from(m.JobEvent).where(m.JobEvent.job_id == id))
            for e in events:
                data = s.JobEventOut.model_validate(e).model_dump(mode="json")
                yield f"id: {e.counter}\nevent: job_event\ndata: {json.dumps(data)}\n\n"
                last = e.counter
            if job is None:
                return
            if job.status in FINISHED and not events:
                # The worker reports how many events it sent; wait until they're stored,
                # but not forever if some were lost.
                deadline = deadline or time.monotonic() + 30
                if stored >= (job.event_count or 0) or time.monotonic() > deadline:
                    yield f"event: end\ndata: {json.dumps({'status': job.status, 'rc': job.rc})}\n\n"
                    return
            if events:
                idle = 0.0
            else:
                idle += 0.5
                if idle >= 15:
                    idle = 0.0
                    yield ": keepalive\n\n"
            time.sleep(0.5)

    return StreamingResponse(
        generate(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


# --- audit log -----------------------------------------------------------------


def _audit_condition(acc: Access):
    """System admins see every entry, organization admins their organizations' entries."""
    if acc.system:
        return true()
    orgs = [o for o in acc.member_orgs if ADMIN in acc.org(o)]
    if not orgs:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed: needs admin on an organization")
    return m.AuditEntry.organization_id.in_(orgs)


MAX_AUDIT_EXPORT = 100_000


# The audit activity chart's categories (and the export's): sign-ins, access (grants, group members, webhook secrets),
# running things (launches, syncs, cancels, certificates), and every other change: configuration.
RUN_ACTIONS = (
    "template.launched",
    "job.relaunched",
    "project.synced",
    "inventory_source.synced",
    "job.canceled",
    "job.certificate_issued",
    "job.reported",
    "job.test_run",
)


def _audit_category():
    A = m.AuditEntry
    return case(
        (A.action.startswith("session."), "authentication"),
        (or_(A.object_type.in_(("grant", "webhook_secret")), A.action.startswith("user_group.member_")), "access"),
        (A.action.in_(RUN_ACTIONS), "runs"),
        else_="configuration",
    )


class AuditFilter:
    """The audit log's filters, shared with its export and activity: a period; organization (ids, or
    "none": entries of no organization, users and sign-ins; several: any of them); actor (usernames or the
    system's reasons); action (exact, all of a kind ending in ".", "project.", or all of a verb,
    "*.deleted"); object_type; result (success, or failed: failed sign-ins); object (an object's id: its own
    entries and those of its parts, an inventory's hosts, a project's grants); q (in the object's and the
    actor's name and the action)."""

    def __init__(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        organization: Annotated[list[str] | None, Query()] = None,
        actor: Annotated[list[str] | None, Query()] = None,
        action: Annotated[list[str] | None, Query()] = None,
        object_type: Annotated[list[str] | None, Query()] = None,
        result: Annotated[list[str] | None, Query()] = None,
        object: Annotated[str | None, Query(max_length=63)] = None,
        q: Annotated[str | None, Query(max_length=200)] = None,
    ) -> None:
        self.orgs, self.no_org = [], False
        for o in organization or []:
            if o == "none":
                self.no_org = True
                continue
            try:
                self.orgs.append(uuid.UUID(o))
            except ValueError:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, f"organization: an id or none, not {o!r}"
                ) from None
        if bad := [r for r in result or [] if r not in ("success", "failed")]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"result: success or failed, not {bad[0]!r}")
        self.start, self.end, self.object = start, end, object
        self.actor, self.action, self.object_type = actor or [], action or [], object_type or []
        self.result = set(result or [])
        self.q = (q or "").strip()

    def where(self, acc: Access, with_object_type: bool = True, with_actor: bool = True) -> list:
        A = m.AuditEntry
        conds = [_audit_condition(acc)]
        if self.start is not None:
            conds.append(A.time >= self.start)
        if self.end is not None:
            conds.append(A.time < self.end)
        if self.orgs or self.no_org:
            conds.append(
                or_(
                    *([A.organization_id.in_(self.orgs)] if self.orgs else []),
                    *([A.organization_id.is_(None)] if self.no_org else []),
                )
            )
        if with_actor and self.actor:
            conds.append(A.actor_name.in_(self.actor))
        if self.action:
            conds.append(
                or_(
                    *(
                        A.action.startswith(a, autoescape=True)
                        if a.endswith(".")
                        else A.action.endswith(a[1:], autoescape=True)
                        if a.startswith("*.")
                        else A.action == a
                        for a in self.action
                    )
                )
            )
        if with_object_type and self.object_type:
            conds.append(A.object_type.in_(self.object_type))
        if len(self.result) == 1:
            failed = A.action.endswith(".failed", autoescape=True)
            conds.append(failed if "failed" in self.result else ~failed)
        if self.object:
            conds.append(or_(A.object_id == self.object, A.parent_id == self.object))
        if self.q:
            pattern = contains(self.q)
            conds.append(
                or_(
                    A.object_name.ilike(pattern, escape="\\"),
                    A.actor_name.ilike(pattern, escape="\\"),
                    A.action.ilike(pattern, escape="\\"),
                )
            )
        return conds


AuditFilterDep = Annotated[AuditFilter, Depends()]


@admin.get("/audit", response_model=s.AuditOut)
def list_audit(
    session: SessionDep,
    acc: AccessDep,
    f: AuditFilterDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    sort: Annotated[str, Query(pattern="^(time|actor|action|result)$")] = "time",
    dir: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
):
    """The audit log, newest first or sorted by a column (ties newest first), with the filters' choices: the
    object types and actors of the matching entries (each ignoring its own filter)."""
    A = m.AuditEntry
    conds = f.where(acc)
    total = session.scalar(select(func.count()).select_from(A).where(*conds))
    column = {
        "time": A.id,
        "actor": func.lower(A.actor_name),
        "action": A.action,
        "result": A.action.endswith(".failed", autoescape=True),
    }[sort]
    order = [column.asc() if dir == "asc" else column.desc()] + ([A.id.desc()] if sort != "time" else [])
    items = session.scalars(select(A).where(*conds).order_by(*order).limit(limit).offset(offset)).all()
    types = session.scalars(
        select(A.object_type)
        .where(*f.where(acc, with_object_type=False))
        .group_by(A.object_type)
        .order_by(A.object_type)
    ).all()
    actors = session.scalars(
        select(A.actor_name)
        .where(*f.where(acc, with_actor=False))
        .group_by(A.actor_name)
        .order_by(func.count().desc(), A.actor_name)
        .limit(50)
    ).all()
    return {"total": total, "items": items, "object_types": types, "actors": sorted(actors, key=str.lower)}


@admin.get("/audit/activity", response_model=s.AuditActivityOut)
def audit_activity(
    session: SessionDep, acc: AccessDep, f: AuditFilterDep, tz: Annotated[str, Query(max_length=64)] = "UTC"
):
    """The matching entries per day (in tz) and category, for the audit log's chart."""
    A = m.AuditEntry
    try:
        ZoneInfo(tz)
    except ValueError, ZoneInfoNotFoundError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "tz: not a time zone") from None
    day = func.date(func.timezone(tz, A.time)).label("day")
    category = _audit_category().label("category")
    rows = session.execute(
        select(day, category, func.count()).where(*f.where(acc)).group_by(day, category).order_by(day)
    ).all()
    days: dict = {}
    for d, cat, n in rows:
        days.setdefault(d, {"day": d, "configuration": 0, "access": 0, "authentication": 0, "runs": 0})[cat] = n
    return {"days": list(days.values())}


AUDIT_COLUMNS = [
    "id",
    "time",
    "actor_type",
    "actor_id",
    "actor_name",
    "source",
    "forwarded_for",
    "user_agent",
    "request_id",
    "action",
    "object_type",
    "object_id",
    "object_name",
    "parent_type",
    "parent_id",
    "organization_id",
    "team_id",
    "changes",
    "prev_hash",
    "hash",
]


def _audit_row(e: m.AuditEntry) -> dict:
    return {
        "id": e.id,
        "time": e.time.isoformat(),
        "actor_type": e.actor_type,
        "actor_id": str(e.actor_id) if e.actor_id else None,
        "actor_name": e.actor_name,
        "source": e.source,
        "forwarded_for": e.forwarded_for,
        "user_agent": e.user_agent,
        "request_id": e.request_id,
        "action": e.action,
        "object_type": e.object_type,
        "object_id": e.object_id,
        "object_name": e.object_name,
        "parent_type": e.parent_type,
        "parent_id": e.parent_id,
        "organization_id": str(e.organization_id) if e.organization_id else None,
        "team_id": str(e.team_id) if e.team_id else None,
        "changes": e.changes,
        "prev_hash": e.prev_hash,
        "hash": e.hash,
    }


@admin.get("/audit/export")
def export_audit(
    session: SessionDep,
    acc: AccessDep,
    f: AuditFilterDep,
    format: Annotated[str, Query(pattern="^(csv|jsonl)$")] = "csv",
):
    """The matching entries, newest first (at most MAX_AUDIT_EXPORT): JSON lines with every field, as
    SIEMs read them, or CSV with the changes as JSON in one column. Both keep the hashes, so a copy can be
    checked against the chain."""
    A = m.AuditEntry
    rows = (
        _audit_row(e)
        for e in session.scalars(
            select(A)
            .where(*f.where(acc))
            .order_by(A.id.desc())
            .limit(MAX_AUDIT_EXPORT)
            .execution_options(yield_per=1000)
        )
    )
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    if format == "jsonl":
        body = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
        return Response(
            body,
            media_type="application/x-ndjson; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="audit-{stamp}.jsonl"'},
        )
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(AUDIT_COLUMNS)
    for r in rows:
        w.writerow(
            [
                json.dumps(r[k], ensure_ascii=False, sort_keys=True)
                if isinstance(r[k], dict)
                else ("" if r[k] is None else r[k])
                for k in AUDIT_COLUMNS
            ]
        )
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="audit-{stamp}.csv"'},
    )


@admin.get("/audit/verify", response_model=s.AuditCheckOut)
def verify_audit(session: SessionDep, _: AdminUser):
    """Checks the whole hash chain: that no entry was changed, removed or put in between."""
    return audit.verify(session)


@admin.get("/audit/{id}", response_model=s.AuditEntryOut)
def get_audit_entry(id: int, session: SessionDep, acc: AccessDep):
    """One entry, for a link to it; 404 for entries the user may not read."""
    entry = session.scalar(select(m.AuditEntry).where(m.AuditEntry.id == id, _audit_condition(acc)))
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "entry not found")
    return entry


# --- internal: worker --------------------------------------------------------------


@internal.post("/jobs/{id}/start", response_model=s.JobOut)
def start_job(id: uuid.UUID, body: s.StartIn, session: SessionDep, request: Request):
    """A worker took the job. Refused unless the job is still pending, assigned to that worker, and the worker
    is online (not down or disabled); a refused job is assigned again (dispatch.py). A worker that was restarted
    asks for its unfinished jobs again: one that ran there ended with the worker."""
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if body.restarted and job.status == "running" and job.worker == body.worker:
        ended = "canceled" if job.cancel_requested_at is not None else "error"
        error = f"the worker {body.worker} was stopped while the job ran"
        finish_job(id, s.FinishIn(status=ended, error=error), session, request)
        raise HTTPException(status.HTTP_409_CONFLICT, error)
    if job.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is {job.status}")
    if job.assigned_worker != body.worker:
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is assigned to {job.assigned_worker}")
    worker = session.scalars(select(m.Worker).where(m.Worker.name == body.worker)).first()
    if worker is None or worker.state != "online":
        raise HTTPException(status.HTTP_409_CONFLICT, f"worker is {worker.state if worker else 'unknown'}")
    job.status, job.worker, job.started_at = "running", body.worker, datetime.now(UTC)
    if job.kind == "project_sync" and job.project_id is not None:
        project = session.get(m.Project, job.project_id, with_for_update=True)
        if project is not None and project.sync_job_id == job.id:
            project.sync_status = "running"
    if job.kind == "inventory_sync" and job.inventory_source_id is not None:
        src = session.get(m.InventorySource, job.inventory_source_id, with_for_update=True)
        if src is not None and src.sync_job_id == job.id:
            src.sync_status = "running"
    if job.kind == "library_sync" and job.library_remote_source_id is not None:
        remote = session.get(m.LibraryRemoteSource, job.library_remote_source_id, with_for_update=True)
        if remote is not None and remote.sync_job_id == job.id:
            remote.sync_status = "running"
    commit(session)
    telemetry.JOB_WAIT.record((job.started_at - job.created_at).total_seconds(), {"kind": job.kind})
    return job


MAX_RUNTIME_CERTIFICATES = 1000
DESTINATION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,252}:[0-9]{1,5}$")


def _runtime_certificate(session, settings, job: m.Job, body: s.CertificateIn) -> s.CertificateOut:
    """A certificate for one host the playbook added at run time behind a gateway (job_certificate)."""
    if job.strict_scope is not False:
        raise HTTPException(status.HTTP_409_CONFLICT, "strict scope: no hosts added at run time")
    if (
        len(body.destinations) != 1
        or not DESTINATION_RE.match(body.destinations[0])
        or not 0 < int(body.destinations[0].rsplit(":", 1)[1]) < 65536
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "destinations: one address:port")
    if job.runtime_certificates >= MAX_RUNTIME_CERTIFICATES:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"at most {MAX_RUNTIME_CERTIFICATES} certificates for hosts added at run time"
        )
    validity = timedelta(hours=settings.cert_validity_hours)
    try:
        cert = certs.sign(certs.load_ca(settings.ca_key), body.public_key, str(job.id), body.destinations, validity)
    except certs.CertError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    job.runtime_certificates += 1
    session.info["reason"] = f"worker {job.worker}"
    audit.record(
        session,
        "job.certificate_issued",
        "job",
        job.id,
        f"#{job.number} {job.template_name}",
        {
            "destinations": body.destinations,
            "runtime_host": body.runtime_host,
            "valid_hours": settings.cert_validity_hours,
        },
        organization_id=job.organization_id,
        team_id=job.team_id,
    )
    commit(session)
    return s.CertificateOut(
        certificate=cert, key_id=certs.key_id(str(job.id), body.destinations), valid_before=datetime.now(UTC) + validity
    )


@internal.post("/jobs/{id}/certificate", response_model=s.CertificateOut)
def job_certificate(id: uuid.UUID, body: s.CertificateIn, session: SessionDep, request: Request):
    """Sign the job's gateway key. Once per job, while it runs, and only for
    destinations in the job's inventory. With runtime_host: for a host the
    playbook added at run time behind a gateway, one destination, any address;
    not for jobs with strict scope, at most MAX_RUNTIME_CERTIFICATES per job."""
    settings = request.app.state.settings
    if settings.ca_key is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "no CA configured (GLODRIK_CA_KEY)")
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is {job.status}")
    if body.runtime_host is not None:
        return _runtime_certificate(session, settings, job, body)
    if job.certificate_issued_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "a certificate was already issued for this job")
    if not body.destinations:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "destinations: empty")
    try:
        allowed = jobspec.allowed_destinations(session, job)
    except jobspec.SpecError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    outside = sorted(set(body.destinations) - allowed)
    if outside:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"destinations not in the job's inventory: {outside}"
        )
    destinations = sorted(set(body.destinations))
    validity = timedelta(hours=settings.cert_validity_hours)
    try:
        cert = certs.sign(certs.load_ca(settings.ca_key), body.public_key, str(job.id), destinations, validity)
    except certs.CertError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    job.certificate_issued_at = datetime.now(UTC)
    session.info["reason"] = f"worker {job.worker}"
    audit.record(
        session,
        "job.certificate_issued",
        "job",
        job.id,
        f"#{job.number} {job.template_name}",
        {"destinations": destinations, "valid_hours": settings.cert_validity_hours},
        organization_id=job.organization_id,
        team_id=job.team_id,
    )
    commit(session)
    return s.CertificateOut(
        certificate=cert,
        key_id=certs.key_id(str(job.id), destinations),
        valid_before=job.certificate_issued_at + validity,
    )


@internal.put("/jobs/{id}/step", status_code=204)
def job_step(id: uuid.UUID, body: s.StepIn, session: SessionDep):
    """What a running job's worker does before the job's output starts, for its page."""
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is {job.status}")
    job.step, job.step_started_at = body.step, datetime.now(UTC)
    commit(session)


@internal.put("/jobs/{id}/scope", status_code=204)
def job_scope(id: uuid.UUID, body: s.ScopeIn, session: SessionDep):
    """The hosts in a running job's scope, known before its playbook starts: the job list shows how many
    are done. finish reports them again."""
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is {job.status}")
    job.scope = body.hosts
    commit(session)


@internal.post("/jobs/{id}/finish", response_model=s.JobOut)
def finish_job(id: uuid.UUID, body: s.FinishIn, session: SessionDep, request: Request):
    """See lifecycle.finish: a sync's waiting jobs get its commit and go on the queue, or fail with it."""
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status not in ("pending", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is already {job.status}")
    done = lifecycle.finish(
        session,
        job,
        body.status,
        rc=body.rc,
        ee_digest=body.ee_digest,
        scope=body.scope,
        error=body.error,
        event_count=body.event_count,
        revision=body.project_revision,
        playbooks=body.playbooks,
        submodules=[sm.model_dump() for sm in body.project_submodules],
        source=body.project_source,
        content=body.project_content_revision,
        warnings=body.warnings,
        catalog=body.catalog.model_dump() if body.catalog is not None else None,
        synced_branch=body.synced_branch,
        inventory=body.inventory,
        inventory_partial=body.inventory_partial,
        library=body.library,
        reported_facts=body.facts,
        settings=request.app.state.settings,
    )
    if done.sync_again is not None and (project := session.get(m.Project, done.sync_again)) is not None:
        _sync_job(session, project, None, launched_by="push (during the last sync)", trigger="webhook")
    commit(session)
    for sha in done.files:
        library_jobs.remove_file(request.app.state.settings, sha)
    lifecycle.publish(request.app.state.valkey, request.app.state.keys, done)
    # A playbook job's end may let the next of its template start (dispatch.py).
    if done.released or done.sync_again or job.template_id is not None:
        _dispatch(request)
    return job


@internal.post("/workers/{name}/heartbeat", response_model=s.HeartbeatOut)
def worker_heartbeat(name: s.WorkerName, body: s.HeartbeatIn, session: SessionDep, request: Request):
    """Registers the worker or updates it, with its checks of the gateways (gateway_checks.py). The answer says its
    state, whether to resync (once per request by an admin), its self-healing setting, its jobs at a time,
    Library jobs and threads as an admin chose them, for workers taking playbooks the gateways to check and, for
    workers that synced commits other workers need, the archives to make (project_archives.py)."""
    now = datetime.now(UTC)
    worker = session.scalars(select(m.Worker).where(m.Worker.name == name).with_for_update()).first()
    new = worker is None
    if worker is None:
        worker = m.Worker(id=uuid.uuid4(), name=name, role=body.role, last_seen_at=now)
        session.add(worker)
    came_back = (
        not new and (now - worker.last_seen_at).total_seconds() > request.app.state.settings.worker_offline_seconds
    )
    worker.role, worker.source, worker.version = body.role, body.source, body.version
    zone_id = zone_for_worker(session, body.zone)
    if zone_id != worker.zone_id:
        worker.zone_id = zone_id
        came_back = True  # wakes the dispatcher: the zone's jobs may wait for it
    worker.running, worker.last_seen_at = body.running, now
    if body.images is not None:
        worker.images = [i.model_dump() for i in body.images]
    if body.gateway_checks:
        session.flush()  # a new worker's row, for its checks
        gateway_checks.record(session, worker, body.gateway_checks, now)
    worker.capacity = body.capacity.model_dump() if body.capacity is not None else None
    worker.library = body.library.model_dump() if body.library is not None else None
    resync = worker.resync_requested_at is not None
    worker.resync_requested_at = None
    inspect = environments.claim(session, worker, now)
    release_tags = updates.claim_check(session, request.app.state.settings, worker, now)
    commit(session)
    if new or came_back:
        request.app.state.dispatcher.wake()
    settings = request.app.state.settings
    return s.HeartbeatOut(
        state=worker.state,
        resync=resync,
        self_heal=worker.self_heal,
        self_heal_minutes=worker.self_heal_minutes,
        parallel_jobs=worker.parallel_jobs,
        library_jobs=worker.library_jobs,
        library_threads=worker.library_threads,
        inspect=inspect,
        release_tags=release_tags,
        telemetry={"endpoint": settings.otlp_endpoint, "headers": settings.otlp_headers},
        gateways=gateway_checks.targets(session) if body.role in dispatch.PLAYBOOKS else [],
        version=topology.version(),
        compatible=versions.compatible(body.version),
        archives=[
            s.WantedArchive(**a) for a in project_archives.wanted(session, worker, settings.worker_offline_seconds)
        ],
    )


@internal.get("/workers/{name}/projects", response_model=list[s.CopyTarget])
def worker_projects(name: s.WorkerName, session: SessionDep):
    """The git projects a copying worker should have, with where their latest successful sync is."""
    rows = session.execute(
        select(m.Job.project_id, m.Job.project_source)
        .where(
            m.Job.kind == "project_sync",
            m.Job.status == "successful",
            m.Job.project_id.is_not(None),
            m.Job.project_source.is_not(None),
        )
        .order_by(m.Job.project_id, m.Job.finished_at.desc())
        .distinct(m.Job.project_id)
    ).all()
    return [s.CopyTarget(project_id=pid, source=source) for pid, source in rows if pid and source]


@internal.get("/workers/{name}/retention", response_model=s.RetentionOut)
def worker_retention(name: s.WorkerName, session: SessionDep, request: Request, project: uuid.UUID | None = None):
    """The git projects (or just project) and, per project, the commits workers keep (retention.py).
    Workers remove clones of projects not listed; those that sync drop other commits' refs when prune is
    set, asking per project while they hold its lock."""
    days = request.app.state.settings.commit_retention_days
    keep = retention.keep_commits(session, days, project_id=project)
    busy = retention.syncing(session, keep.keys())
    return s.RetentionOut(
        prune=days > 0,
        retention_days=days,
        projects=[
            s.RetainedProject(project_id=pid, keep=sorted(commits), syncing=pid in busy)
            for pid, commits in keep.items()
        ],
    )


@internal.put("/workers/{name}/copies/{project_id}", status_code=204)
def worker_copy(name: s.WorkerName, project_id: uuid.UUID, body: s.CopyIn, session: SessionDep, request: Request):
    """A copy's state. ok: the copy holds what the source had when it started (as_of). failed (after all
    attempts): the worker goes down. missing: the source has no clone of the project; the copy can't be used,
    but the worker isn't at fault and stays as it is. A down worker without failed copies is online again."""
    worker = session.scalars(select(m.Worker).where(m.Worker.name == name).with_for_update()).first()
    if worker is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "worker not registered")
    if session.get(m.Project, project_id) is None:
        return Response(status_code=204)  # deleted meanwhile
    copy = session.get(m.WorkerCopy, (worker.id, project_id))
    if copy is None:
        copy = m.WorkerCopy(worker_id=worker.id, project_id=project_id, status=body.status)
        session.add(copy)
    copy.status, copy.source = body.status, body.source
    if body.status == "ok":
        copy.as_of, copy.error = body.started_at, None
    elif body.status in ("failed", "missing"):
        copy.error = body.error
    session.flush()
    if body.status == "failed" and worker.state == "online":
        worker.state, worker.down_reason = "down", f"copy of a project failed: {body.error}"
    elif body.status == "ok" and worker.state == "down":
        failed = session.scalars(
            select(func.count())
            .select_from(m.WorkerCopy)
            .where(m.WorkerCopy.worker_id == worker.id, m.WorkerCopy.status == "failed")
        ).one()
        if not failed:
            worker.state, worker.down_reason = "online", None
    commit(session)
    request.app.state.dispatcher.wake()
    return Response(status_code=204)


@internal.post("/variable-previews/{id}/start")
def start_variable_preview(id: uuid.UUID, body: s.StartIn, session: SessionDep, request: Request) -> dict:
    """A worker took the preview: {"spec": a playbook job's spec (jobspec.build_preview), "host"}. Refused unless
    it's pending on that worker."""
    p = session.scalars(select(m.VariablePreview).where(m.VariablePreview.id == id).with_for_update()).first()
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "variable preview not found")
    if p.status != "pending" or p.worker != body.worker:
        raise HTTPException(status.HTTP_409_CONFLICT, f"variable preview is {p.status}")
    try:
        spec = jobspec.build_preview(session, p, request.app.state.settings.secret_key)
    except jobspec.SpecError as e:
        p.status, p.error, p.finished_at = "failed", str(e), datetime.now(UTC)
        commit(session)
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    spec["mask_patterns"] = list(request.app.state.settings.mask_patterns)
    p.status, p.started_at = "running", datetime.now(UTC)
    commit(session)
    return {"spec": spec, "host": p.host}


@internal.post("/variable-previews/{id}/finish", status_code=204)
def finish_variable_preview(id: uuid.UUID, body: s.PreviewFinishIn, session: SessionDep):
    p = session.scalars(select(m.VariablePreview).where(m.VariablePreview.id == id).with_for_update()).first()
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "variable preview not found")
    if p.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, f"variable preview is {p.status}")
    p.status, p.result, p.error, p.finished_at = body.status, body.result, body.error, datetime.now(UTC)
    commit(session)


@internal.get("/jobs/{id}/spec")
def job_spec(id: uuid.UUID, session: SessionDep, request: Request) -> dict:
    """The job spec v1, with decrypted credentials. Only for the worker. The credentials it holds are recorded
    as the job's (a credential's Jobs tab); a spec fetched again adds any it didn't hold before. The members picked
    from gateway groups are kept: a spec fetched again has the same."""
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    used: set[uuid.UUID] = set()
    try:
        settings = request.app.state.settings
        spec = jobspec.build(
            session,
            job,
            settings.secret_key,
            used,
            settings.public_url,
            host_request_url=settings.host_request_url,
            with_host_requests=True,
        )
    except jobspec.SpecError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    spec["mask_patterns"] = list(request.app.state.settings.mask_patterns)  # the worker masks with them too
    if (cache := facts.for_spec(session, job, request.app.state.settings.fact_cache_hours)) is not None:
        spec["fact_cache"] = cache
    if used:
        session.execute(
            pg_insert(m.job_credentials)
            .values([{"job_id": job.id, "credential_id": c} for c in used])
            .on_conflict_do_nothing()
        )
    commit(session)
    return spec


# --- notifications -----------------------------------------------------------------
# Notifiers are owned like credentials; subscribing one to a place needs use on
# it and edit on the place.

SUBSCRIPTION_SCOPES = {
    "organization": m.Organization,
    "team": m.Team,
    "folder": m.Folder,
    "template": m.Template,
    "project": m.Project,
    "inventory": m.Inventory,
    "namespace": m.LibraryNamespace,
    "remote_source": m.LibraryRemoteSource,
}


def _check_notifier(
    session, acc, n: m.Notifier, key: bytes, webhook_url: str | None, current: uuid.UUID | None = None
) -> None:
    """An e-mail notifier's SMTP credential and sender; a Teams notifier's webhook URL (encrypted here) and its
    optional Entra app credential."""

    def refuse(detail: str) -> NoReturn:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)

    if n.kind == "email":
        if webhook_url is not None:
            refuse("webhook_url: only for Teams notifiers")
        if n.credential_id is None or not n.sender:
            refuse("credential_id and sender: required for e-mail notifiers")
    else:
        service = teams if n.kind == "teams" else slack
        if n.sender or n.recipients or n.notify_launcher:
            refuse("sender, recipients and notify_launcher: only for e-mail notifiers")
        if webhook_url is not None:
            if (why := service.check_webhook_url(webhook_url)) is not None:
                refuse(f"webhook_url: {why}")
            n.secret = crypto.encrypt_value(key, "notifier", n.id, webhook_url)
            n.webhook_host = service.webhook_host(webhook_url)
        if n.secret is None:
            refuse(f"webhook_url: required for {'Teams' if n.kind == 'teams' else 'Slack'} notifiers")
        if n.kind == "slack" and n.credential_id is not None:
            refuse("credential_id: Slack notifiers have none")
    cred = use_ref(session, acc, "credential", n.credential_id, "credential_id", n.organization_id, current=current)
    want = {"email": "smtp", "teams": "entra"}.get(n.kind)
    if cred is not None and cred.kind != want:
        refuse(f"credential_id: not {'an SMTP' if want == 'smtp' else 'a Microsoft Entra app'} credential")


@admin.get("/notifiers", response_model=list[s.NotifierOut])
def list_notifiers(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    """With use_count (where each is attached) and deliveries (its notifications of the last 30 days by status)."""
    found = _list_owned(session, acc, "notifier", organization, team)
    ids = [n.id for n in found]
    S, N = m.NotificationSubscription, m.Notification
    uses = (
        dict(
            session.execute(
                select(S.notifier_id, func.count()).where(S.notifier_id.in_(ids)).group_by(S.notifier_id)
            ).all()
        )
        if ids
        else {}
    )
    since = datetime.now(UTC) - timedelta(days=30)
    sent: dict[uuid.UUID, dict[str, int]] = {}
    if ids:
        for nid, st, count in session.execute(
            select(N.notifier_id, N.status, func.count())
            .where(N.notifier_id.in_(ids), N.created_at >= since)
            .group_by(N.notifier_id, N.status)
        ):
            sent.setdefault(nid, {})[st] = count
    for n in found:
        n.use_count = uses.get(n.id, 0)
        n.deliveries = {st: sent.get(n.id, {}).get(st, 0) for st in ("sent", "failed", "pending")}
    return found


@admin.get("/notifiers/{id}/history", response_model=s.AuditOut)
def notifier_history(
    id: uuid.UUID,
    session: SessionDep,
    acc: AccessDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The notifier's changes, newest first. For everyone who sees it. Where it's attached is in the places'
    history (their Notifications tab)."""
    _owned(session, acc, "notifier", id, VIEW)
    return _history(session, _own_and_grants("notifier", id), limit, offset)


@admin.post("/notifiers", response_model=s.NotifierOut, status_code=201)
def create_notifier(body: s.NotifierIn, session: SessionDep, request: Request, acc: AccessDep):
    """Needs edit where it's owned and use on its credential (an SMTP server; a Teams notifier's Entra app)."""
    n = m.Notifier(
        id=uuid.uuid4(),
        **body.model_dump(exclude={"organization_id", "team_id", "webhook_url"}),
        **_owner(session, acc, body),
    )
    n.sender = n.sender or ""
    _check_notifier(session, acc, n, request.app.state.settings.secret_key, body.webhook_url)
    session.add(n)
    commit(session)
    return _done(acc, "notifier", n)


@admin.post("/notifiers/{id}/copy", response_model=s.NotifierOut, status_code=201)
def copy_notifier(id: uuid.UUID, body: s.ObjectCopyIn, session: SessionDep, request: Request, acc: AccessDep):
    """A new notifier with the same settings and webhook URL, of the same owner; its subscriptions stay the
    original's. Needs edit on it, as its webhook URL goes along, and what creating the copy needs."""
    n = _owned(session, acc, "notifier", id, EDIT)
    url = None
    if n.secret is not None:
        try:
            url = crypto.decrypt_value(request.app.state.settings.secret_key, "notifier", n.id, n.secret)
        except crypto.DecryptError:
            raise HTTPException(status.HTTP_409_CONFLICT, f"the original's webhook URL {crypto.UNREADABLE}") from None
    copy = _copy_body(n, s.NotifierIn, name=body.name, sender=n.sender or None, webhook_url=url)
    return create_notifier(copy, session, request, acc)


@admin.get("/notifiers/{id}", response_model=s.NotifierOut)
def get_notifier(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return _owned(session, acc, "notifier", id, VIEW)


@admin.patch("/notifiers/{id}", response_model=s.NotifierOut)
def update_notifier(id: uuid.UUID, body: s.NotifierPatch, session: SessionDep, request: Request, acc: AccessDep):
    n = _owned(session, acc, "notifier", id, EDIT)
    old = n.credential_id
    _move_owner(session, acc, n, body)
    _no_nulls(
        body,
        "name",
        "recipients",
        "notify_launcher",
        "webhook_url",
        *(("credential_id", "sender") if n.kind == "email" else ()),
    )
    apply(n, body, skip=("team_id", "webhook_url"))
    n.sender = n.sender or ""
    _check_notifier(session, acc, n, request.app.state.settings.secret_key, body.webhook_url, current=old)
    commit(session)
    return _done(acc, "notifier", n)


@admin.delete("/notifiers/{id}", status_code=204)
def delete_notifier(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """Its subscriptions and notifications go with it."""
    return delete(session, _owned(session, acc, "notifier", id, EDIT))


@admin.post("/notifiers/{id}/test", response_model=s.NotificationOut)
def test_notifier(id: uuid.UUID, session: SessionDep, request: Request, found: CurrentSession, acc: AccessDep):
    """Sends a test notification now, to the recipients and the user who asks (if notify_launcher), and
    returns how it went; it's kept with the notifier's notifications."""
    notifier = _owned(session, acc, "notifier", id, EDIT)
    n = m.Notification(
        id=uuid.uuid4(),
        notifier_id=notifier.id,
        event="test",
        detail=f"sent by {found.user.username}",
        created_at=datetime.now(UTC),
    )
    to = list(notifier.recipients)
    if notifier.notify_launcher and found.user.email and found.user.email not in to:
        to.append(found.user.email)
    n.attempts = 1
    try:
        notifications.send(
            session, notifier, n, request.app.state.settings.secret_key, request.app.state.settings.public_url, to=to
        )
        n.status, n.sent_at = "sent", datetime.now(UTC)
    except notifications.SendError as e:
        n.status, n.last_error = "failed", str(e)[:2000]
    session.add(n)
    commit(session)
    return n


@admin.get("/notifiers/{id}/preview", response_model=s.MailPreview)
def preview_notifier(
    id: uuid.UUID,
    session: SessionDep,
    request: Request,
    acc: AccessDep,
    job_id: uuid.UUID | None = None,
    event: Literal["started", "finished"] = "finished",
):
    """The mail the notifier would send about a job (one the user sees), or its test mail; nothing is sent.
    The logo is inlined, for showing the HTML in a page."""
    notifier = _owned(session, acc, "notifier", id, VIEW)
    if job_id is not None:
        job = _job(session, acc, job_id)
        ev = "started" if event == "started" else "succeeded" if job.status == "successful" else "failed"
        n = m.Notification(
            id=uuid.uuid4(), notifier_id=notifier.id, event=ev, job_id=job.id, created_at=datetime.now(UTC)
        )
    else:
        n = m.Notification(
            id=uuid.uuid4(), notifier_id=notifier.id, event="test", detail="a preview", created_at=datetime.now(UTC)
        )
    base = request.app.state.settings.public_url
    r = mail.report(session, n, notifier, base)
    out = mail.of(r, logo_src=mail.data_uri_logo())
    return {
        "subject": out.subject,
        "text": out.text,
        "html": out.html,
        "links": bool(base),
        "card": teams.card(r) if notifier.kind == "teams" else None,
        "slack": slack.message(r) if notifier.kind == "slack" else None,
    }


@admin.get("/notifiers/{id}/notifications", response_model=list[s.NotificationOut])
def notifier_notifications(
    id: uuid.UUID, session: SessionDep, acc: AccessDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
):
    """Its latest notifications, newest first, with how sending them went."""
    _owned(session, acc, "notifier", id, VIEW)
    return session.scalars(
        select(m.Notification)
        .where(m.Notification.notifier_id == id)
        .order_by(m.Notification.created_at.desc())
        .limit(limit)
    ).all()


def _scope_caps(session, acc, scope_type: str, obj) -> frozenset[str]:
    if scope_type == "organization":
        return acc.org(obj.id)
    if scope_type == "team":
        return acc.team(obj.id)
    if scope_type == "folder":
        return acc.folder(obj.id)
    if scope_type == "template":
        return acc.template(obj)
    return acc.owned(scope_type, obj)


def _scope_org(session, scope_type: str, obj) -> uuid.UUID:
    if scope_type == "organization":
        return obj.id
    if scope_type in ("team", "project", "inventory", "namespace", "remote_source"):
        return obj.organization_id
    return session.get(m.Team, obj.team_id).organization_id


def _subscription_scope(sub: m.NotificationSubscription) -> tuple[str, uuid.UUID]:
    for kind in SUBSCRIPTION_SCOPES:
        if (v := getattr(sub, f"{kind}_id")) is not None:
            return kind, v
    raise ValueError("subscription without a scope")


def _subscription_out(session, acc, sub: m.NotificationSubscription) -> dict:
    kind, scope_id = _subscription_scope(sub)
    obj = session.get(SUBSCRIPTION_SCOPES[kind], scope_id)
    notifier = session.get(m.Notifier, sub.notifier_id)
    return {
        "id": sub.id,
        "notifier_id": sub.notifier_id,
        "events": sub.events,
        "created_at": sub.created_at,
        "notifier_name": notifier.name if VIEW in acc.owned("notifier", notifier) else None,
        "scope_type": kind,
        "scope_id": scope_id,
        "scope_name": obj.name,
        "editable": EDIT in _scope_caps(session, acc, kind, obj),
    }


@admin.get("/notification-subscriptions", response_model=list[s.SubscriptionOut])
def list_subscriptions(
    session: SessionDep,
    acc: AccessDep,
    notifier: uuid.UUID | None = None,
    scope_type: s.ScopeType | None = None,
    scope_id: uuid.UUID | None = None,
    inherited: bool = False,
):
    """A place's subscriptions (scope_type and scope_id; for everyone who sees the place), or a notifier's
    (for everyone who sees the notifier; places the user doesn't see are left out). With inherited, a place's
    also those of the places above it whose subscriptions reach its jobs (organization, team, folders),
    marked inherited and listed after its own: whoever sees the place sees what notifies about it."""
    S = m.NotificationSubscription
    if notifier is not None:
        _owned(session, acc, "notifier", notifier, VIEW)
        subs = session.scalars(select(S).where(S.notifier_id == notifier)).all()
    elif scope_type is not None and scope_id is not None:
        obj = get_or_404(session, SUBSCRIPTION_SCOPES[scope_type], scope_id)
        need(_scope_caps(session, acc, scope_type, obj), VIEW, scope_type)
        scopes = notifications.place_scopes(session, scope_type, obj) if inherited else {f"{scope_type}_id": [scope_id]}
        subs = session.scalars(select(S).where(or_(*(getattr(S, k).in_(v) for k, v in scopes.items() if v)))).all()
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "notifier, or scope_type with scope_id")
    out = []
    for sub in sorted(subs, key=lambda x: x.created_at):
        kind, sid = _subscription_scope(sub)
        above = notifier is None and (kind, sid) != (scope_type, scope_id)
        if above or VIEW in _scope_caps(session, acc, kind, session.get(SUBSCRIPTION_SCOPES[kind], sid)):
            row = _subscription_out(session, acc, sub)
            if above:
                row.update(inherited=True, editable=False)
            out.append(row)
    return sorted(out, key=lambda r: r.get("inherited", False))


@admin.post("/notification-subscriptions", response_model=s.SubscriptionOut, status_code=201)
def create_subscription(body: s.SubscriptionIn, session: SessionDep, acc: AccessDep):
    obj = get_or_404(session, SUBSCRIPTION_SCOPES[body.scope_type], body.scope_id)
    need(_scope_caps(session, acc, body.scope_type, obj), EDIT, body.scope_type)
    use_ref(session, acc, "notifier", body.notifier_id, "notifier_id", _scope_org(session, body.scope_type, obj))
    sub = m.NotificationSubscription(
        id=uuid.uuid4(),
        notifier_id=body.notifier_id,
        events=sorted(set(body.events)),
        **{f"{body.scope_type}_id": body.scope_id},
    )
    session.add(sub)
    commit(session, unique="the notifier is already attached here")
    return _subscription_out(session, acc, sub)


def _subscription(session, acc, id: uuid.UUID) -> m.NotificationSubscription:
    sub = get_or_404(session, m.NotificationSubscription, id)
    kind, sid = _subscription_scope(sub)
    need(_scope_caps(session, acc, kind, session.get(SUBSCRIPTION_SCOPES[kind], sid)), EDIT, kind)
    return sub


@admin.patch("/notification-subscriptions/{id}", response_model=s.SubscriptionOut)
def update_subscription(id: uuid.UUID, body: s.SubscriptionPatch, session: SessionDep, acc: AccessDep):
    sub = _subscription(session, acc, id)
    if body.events is not None:
        sub.events = sorted(set(body.events))
    commit(session)
    return _subscription_out(session, acc, sub)


@admin.delete("/notification-subscriptions/{id}", status_code=204)
def delete_subscription(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    return delete(session, _subscription(session, acc, id))


# --- schedules ---------------------------------------------------------------------
# A schedule launches a template (run on it) or syncs a project, an inventory
# source or a remote source (use on it). Managing it needs those rights; its runs are for the target's team (or
# organization), not a person's: whatever a template schedule's choices name, the team must be able to use.

# A due run later than this (the API was down) is skipped rather than started late.
MISSED_AFTER = timedelta(hours=1)


def _schedule_target(session, sch: m.Schedule):
    """(kind, object) of the target; the inventory for an inventory source's access."""
    if sch.template_id:
        return "template", session.get(m.Template, sch.template_id)
    if sch.project_id:
        return "project", session.get(m.Project, sch.project_id)
    if sch.remote_source_id:
        return "remote_source", session.get(m.LibraryRemoteSource, sch.remote_source_id)
    return "inventory_source", session.get(m.InventorySource, sch.inventory_source_id)


def _target_caps(acc, session, kind: str, obj) -> frozenset[str]:
    if kind == "template":
        return acc.template(obj)
    if kind in ("project", "remote_source"):
        return acc.owned(kind, obj)
    return acc.owned("inventory", session.get(m.Inventory, obj.inventory_id))


MANAGE = {"template": RUN, "project": USE, "inventory_source": USE, "remote_source": USE}
SCHEDULE_TARGETS: dict[str, Any] = {
    "template": m.Template,
    "project": m.Project,
    "inventory_source": m.InventorySource,
    "remote_source": m.LibraryRemoteSource,
}


def _schedule(session, acc, id: uuid.UUID, cap: str | None = None) -> tuple[m.Schedule, str, Any, frozenset]:
    """The schedule, its target and the caps on it; cap: view, or managing it (run on a template, use else)."""
    sch = get_or_404(session, m.Schedule, id)
    kind, obj = _schedule_target(session, sch)
    caps = _target_caps(acc, session, kind, obj)
    need(caps, VIEW if cap is None else MANAGE[kind], "schedule")
    return sch, kind, obj, caps


def _schedule_out(session, acc, sch: m.Schedule, key: bytes, kind: str | None = None, obj=None, caps=None) -> dict:
    if kind is None:
        kind, obj = _schedule_target(session, sch)
        caps = _target_caps(acc, session, kind, obj)
    last = session.get(m.Job, sch.last_job_id) if sch.last_job_id else None
    changed_by = session.get(m.User, sch.changed_by_id) if sch.changed_by_id else None
    names = []
    if sch.secret_vars:
        try:
            names = sorted(crypto.decrypt_vars(key, sch.id, sch.secret_vars, "schedule"))
        except crypto.DecryptError:
            names = []  # runs say why (_schedule_launch); answering the survey again replaces them
    access = ["view"] + (["edit"] if MANAGE[kind] in caps else [])
    return {
        **{c.name: getattr(sch, c.name) for c in m.Schedule.__table__.columns if c.name != "secret_vars"},
        "target_type": kind,
        "target_id": obj.id,
        "target_name": obj.name,
        "inventory_id": obj.inventory_id if kind == "inventory_source" else None,
        "team_id": obj.inventory.team_id if kind == "inventory_source" else obj.team_id,
        "text": recurrence.describe(sch.rule),
        "secret_var_names": names,
        "changed_by": changed_by.username if changed_by else None,
        "last_job": last,
        "access": access,
    }


def _check_rule(timezone: str, rule: dict) -> dict:
    try:
        recurrence.zone(timezone)
        return recurrence.check(rule)
    except recurrence.RuleError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"rule: {e}") from None


def _schedule_launch(
    session, sch: m.Schedule, kind: str, obj, caps, key: bytes, survey: dict | None = None
) -> tuple[dict, dict]:
    """A template schedule's extra variables and secret answers, checked as a launch checks them. survey: new
    answers (secret ones left out keep the stored ones); None: the stored answers."""
    if kind != "template":
        if sch.limit or sch.extra_vars or sch.choices or sch.survey or (survey or {}):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "limit, extra_vars, choices and survey: only for a template's schedule",
            )
        return {}, {}
    try:
        stored = crypto.decrypt_vars(key, sch.id, sch.secret_vars, "schedule") if sch.secret_vars else {}
    except crypto.DecryptError as e:
        if survey is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"the schedule's secret survey answers {e}: answer the survey again"
            ) from None
        stored = {}  # replaced by the answers given now
    answers = {**(sch.survey or {}), **stored} if survey is None else {**stored, **survey}
    if not obj.survey_enabled:
        answers = {}  # kept for when the survey is on again
    return launch_vars(obj, sch.extra_vars or {}, answers, key)


def _schedule_choices(session, acc, sch: m.Schedule, t: m.Template) -> Choices:
    """A template schedule's choices for the template's prompts, checked as a launch checks them: for its runs,
    with what the template's team may use (TeamAccess); when it's saved, with the editor's rights (acc) too."""
    given = {**s.Choices.model_validate(sch.choices).model_dump(), "limit": sch.limit}
    if acc is not None:
        launch_choices(session, acc, t, given)
    return launch_choices(session, TeamAccess(session, t.team_id, t.team.organization_id), t, given)


def _store_answers(sch: m.Schedule, t: m.Template, answers: dict, key: bytes) -> None:
    """The survey's answers: plain ones as given (checked again at each run), every answer to a password
    question encrypted, shown or not."""
    secret = {q["variable"] for q in survey_mod.password_questions(t.survey)}
    sch.survey = {k: v for k, v in answers.items() if k not in secret}
    secrets = {k: v for k, v in answers.items() if k in secret and isinstance(v, str) and v}
    sch.secret_vars = crypto.encrypt_vars(key, sch.id, secrets, "schedule") if secrets else None


@admin.get("/schedules", response_model=list[s.ScheduleOut])
def list_schedules(
    session: SessionDep,
    request: Request,
    acc: AccessDep,
    organization: uuid.UUID | None = None,
    template: uuid.UUID | None = None,
    project: uuid.UUID | None = None,
    inventory: uuid.UUID | None = None,
    remote_source: uuid.UUID | None = None,
):
    """The schedules whose target the user sees, soonest first (paused ones last). project: its syncs'
    schedules; inventory: its sources'; remote_source: its syncs'."""
    key = request.app.state.settings.secret_key
    return [
        _schedule_out(session, acc, sch, key, kind, obj, caps)
        for sch, kind, obj, caps in _visible_schedules(
            session, acc, organization, template, project, inventory, remote_source
        )
    ]


def _visible_schedules(
    session, acc, organization, template, project, inventory, remote_source=None, enabled_only: bool = False
):
    """The schedules of the list's scope whose target the user sees, with the target and the user's rights on it."""
    stmt = select(m.Schedule)
    if enabled_only:
        stmt = stmt.where(m.Schedule.enabled)
    if organization:
        stmt = stmt.where(m.Schedule.organization_id == organization)
    if template:
        stmt = stmt.where(m.Schedule.template_id == template)
    if project:
        stmt = stmt.where(m.Schedule.project_id == project)
    if remote_source:
        stmt = stmt.where(m.Schedule.remote_source_id == remote_source)
    if inventory:
        stmt = stmt.where(
            m.Schedule.inventory_source_id.in_(
                select(m.InventorySource.id).where(m.InventorySource.inventory_id == inventory)
            )
        )
    for sch in session.scalars(
        stmt.order_by(m.Schedule.enabled.desc(), m.Schedule.next_run_at.asc().nulls_last(), m.Schedule.name)
    ):
        kind, obj = _schedule_target(session, sch)
        caps = _target_caps(acc, session, kind, obj)
        if VIEW in caps:
            yield sch, kind, obj, caps


MAX_PLANNED_DAYS = 14
MAX_PLANNED_RUNS = 500  # per schedule: an every-minute rule would plan 10,080 in a week


@admin.get("/schedules/planned", response_model=list[s.PlannedRunsOut])
def planned_runs(
    session: SessionDep,
    acc: AccessDep,
    start: datetime,
    end: datetime,
    organization: uuid.UUID | None = None,
    template: uuid.UUID | None = None,
    project: uuid.UUID | None = None,
    inventory: uuid.UUID | None = None,
    remote_source: uuid.UUID | None = None,
):
    """The planned runs of the list's enabled schedules (the scope as for GET /schedules) from now or start,
    whichever is later, until end (at most 14 days on): per schedule its runs, at most 500 (more: there are more)."""
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start and end: with a time zone")
    if not start < end or end - start > timedelta(days=MAX_PLANNED_DAYS):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"start before end, at most {MAX_PLANNED_DAYS} days apart"
        )
    after = max(start - timedelta(microseconds=1), datetime.now(UTC))
    out = []
    for sch, *_ in _visible_schedules(
        session, acc, organization, template, project, inventory, remote_source, enabled_only=True
    ):
        runs: list[datetime] = []
        at = recurrence.next_after(sch.rule, sch.timezone, after)
        more = False
        while at is not None and at < end:
            if len(runs) == MAX_PLANNED_RUNS:
                more = True
                break
            runs.append(at)
            at = recurrence.next_after(sch.rule, sch.timezone, at)
        if runs:
            out.append(s.PlannedRunsOut(schedule_id=sch.id, runs=runs, more=more))
    return out


@admin.post("/schedules/preview", response_model=s.SchedulePreviewOut)
def preview_schedule(body: s.SchedulePreviewIn):
    """A rule's next runs from now, for the form."""
    try:
        recurrence.zone(body.timezone)
        rule = recurrence.check(body.rule)
    except recurrence.RuleError as e:
        return {"rule": None, "text": None, "runs": [], "error": str(e)}
    return {
        "rule": rule,
        "text": recurrence.describe(rule),
        "error": None,
        "runs": recurrence.upcoming(rule, body.timezone, datetime.now(UTC), body.count),
    }


@admin.post("/schedules", response_model=s.ScheduleOut, status_code=201)
def create_schedule(body: s.ScheduleIn, session: SessionDep, request: Request, found: CurrentSession, acc: AccessDep):
    """Needs run on the template, or use on the project, the inventory source's inventory or the remote source."""
    key = request.app.state.settings.secret_key
    targets = [(k, v) for k in SCHEDULE_TARGETS if (v := getattr(body, f"{k}_id")) is not None]
    if len(targets) != 1:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "one of template_id, project_id, inventory_source_id and remote_source_id",
        )
    kind, target_id = targets[0]
    obj: Any = get_or_404(session, SCHEDULE_TARGETS[kind], target_id)
    caps = _target_caps(acc, session, kind, obj)
    need(caps, MANAGE[kind], kind.replace("_", " "))
    if kind == "project" and obj.kind != "git":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "project_id: only git projects are synced")
    org = (
        obj.team.organization_id
        if kind == "template"
        else get_or_404(session, m.Inventory, obj.inventory_id).organization_id
        if kind == "inventory_source"
        else obj.organization_id
    )
    sch = m.Schedule(
        id=uuid.uuid4(),
        organization_id=org,
        name=body.name,
        description=body.description,
        enabled=body.enabled,
        timezone=body.timezone,
        rule=_check_rule(body.timezone, body.rule),
        overlap=body.overlap,
        limit=body.limit,
        extra_vars=body.extra_vars,
        choices=body.choices.model_dump(mode="json", exclude_none=True),
        changed_by_id=found.user.id,
        **{f"{kind}_id": target_id},
    )
    _schedule_launch(session, sch, kind, obj, caps, key, survey=body.survey)
    if kind == "template":
        _schedule_choices(session, acc, sch, obj)
        _store_answers(sch, obj, body.survey, key)
    sch.next_run_at = recurrence.next_after(sch.rule, sch.timezone, datetime.now(UTC)) if sch.enabled else None
    session.add(sch)
    commit(session)
    request.app.state.scheduler.wake()
    return _schedule_out(session, acc, sch, key)


@admin.get("/schedules/{id}", response_model=s.ScheduleOut)
def get_schedule(id: uuid.UUID, session: SessionDep, request: Request, acc: AccessDep):
    sch, kind, obj, caps = _schedule(session, acc, id)
    return _schedule_out(session, acc, sch, request.app.state.settings.secret_key, kind, obj, caps)


@admin.patch("/schedules/{id}", response_model=s.ScheduleOut)
def update_schedule(
    id: uuid.UUID, body: s.SchedulePatch, session: SessionDep, request: Request, found: CurrentSession, acc: AccessDep
):
    """Needs what creating it needs; its runs stay the target's team's."""
    key = request.app.state.settings.secret_key
    sch, kind, obj, caps = _schedule(session, acc, id, cap="manage")
    _no_nulls(body, "name", "enabled", "timezone", "rule", "overlap", "extra_vars", "choices", "survey")
    apply(sch, body, skip=("rule", "survey", "choices"))
    if body.choices is not None:
        sch.choices = body.choices.model_dump(mode="json", exclude_none=True)
    if "rule" in body.model_fields_set or "timezone" in body.model_fields_set:
        sch.rule = _check_rule(sch.timezone, body.rule if body.rule is not None else sch.rule)
    survey = body.survey if "survey" in body.model_fields_set else None
    try:
        stored = crypto.decrypt_vars(key, sch.id, sch.secret_vars, "schedule") if sch.secret_vars else {}
    except crypto.DecryptError:
        stored = {}  # unreadable: answering the survey again replaces them; else _schedule_launch says why
    _schedule_launch(session, sch, kind, obj, caps, key, survey=survey)
    if kind == "template":
        _schedule_choices(session, acc, sch, obj)
        if survey is not None:
            _store_answers(sch, obj, {**stored, **survey}, key)
    sch.changed_by_id = found.user.id
    if body.model_fields_set & {"enabled", "rule", "timezone"}:
        # When it runs changed: from now on. Other changes keep the next run.
        sch.next_run_at = recurrence.next_after(sch.rule, sch.timezone, datetime.now(UTC)) if sch.enabled else None
        sch.last_error = None
    commit(session)
    request.app.state.scheduler.wake()
    return _schedule_out(session, acc, sch, key, kind, obj, caps)


@admin.delete("/schedules/{id}", status_code=204)
def delete_schedule(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    sch, *_ = _schedule(session, acc, id, cap="manage")
    return delete(session, sch)


def run_schedule(session, state, sch: m.Schedule, now: datetime) -> m.Job | None:
    """A due schedule (locked by the caller): starts its job, or records why not, and moves on to its next
    run. The next run is set before the job starts, as starting it commits."""
    due = sch.next_run_at or now
    sch.next_run_at = recurrence.next_after(sch.rule, sch.timezone, max(due, now))
    session.info["reason"] = f"schedule {sch.name}"
    kind, obj = _schedule_target(session, sch)
    error, job = None, None
    try:
        last = session.get(m.Job, sch.last_job_id) if sch.last_job_id else None
        who = f"schedule ({sch.name})"
        if now - due > MISSED_AFTER:
            error = f"missed the run at {due.astimezone(UTC):%Y-%m-%d %H:%M} UTC: Glodrik wasn't running"
        elif sch.overlap == "skip" and last is not None and last.status not in FINISHED:
            error = f"skipped a run: job #{last.number} hadn't finished"
        elif kind == "template":
            extra_vars, secrets = _schedule_launch(session, sch, kind, obj, None, state.settings.secret_key)
            choices = _schedule_choices(session, None, sch, obj)
            sch.last_run_at, sch.last_error = now, None
            job = _start(
                session,
                state,
                None,
                obj,
                choices,
                extra_vars=extra_vars,
                secrets=secrets,
                trigger="schedule",
                schedule=sch,
                launched_by=who,
            )
        elif kind == "project":
            session.refresh(obj, with_for_update=True)
            if obj.sync_status in ("pending", "running"):
                error = "skipped a run: a sync of the project was already running"
            else:
                job = _sync_job(session, obj, None, launched_by=who, trigger="schedule")
        elif kind == "remote_source":
            from .library_jobs import sync_job

            session.refresh(obj, with_for_update=True)
            if obj.sync_status in ("pending", "running"):
                error = "skipped a run: a sync of the remote source was already running"
            elif not obj.collections and not obj.roles:
                error = "the remote source names no collections or roles to sync"
            else:
                job = sync_job(session, obj, None, trigger="schedule", launched_by=who)
        else:
            session.refresh(obj, with_for_update=True)
            if obj.sync_status in ("pending", "running"):
                error = "skipped a run: a sync of the source was already running"
            else:
                job = _inventory_sync_job(session, obj, None, trigger="schedule", launched_by=who)
    except HTTPException as e:
        session.rollback()
        sch = session.get(m.Schedule, sch.id, with_for_update=True)
        sch.next_run_at = recurrence.next_after(sch.rule, sch.timezone, max(due, now))
        error, job = str(e.detail), None
    if job is not None:
        job.schedule_id, job.schedule_name = sch.id, sch.name
        sch.last_job_id, sch.last_run_at, sch.last_error = job.id, now, None
    else:
        sch.last_error = error
        notifications.queue_not_started(session, sch, error or "")
    commit(session)
    if job is not None and job.status == "pending":
        dispatch_now(state)
    return job


router.include_router(admin)
router.include_router(internal)
