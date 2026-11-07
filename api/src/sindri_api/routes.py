"""API routes. Signing in, /api/me and /api/health work for everyone; everything else needs an admin's
session for now, and /api/internal needs the worker token."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError

from . import auth, certs, crypto, jobspec, queue, summaries
from . import models as m
from . import schemas as s
from .app import Admin, AdminUser, CurrentSession, SessionDep, Worker, health

router = APIRouter(prefix="/api")
admin = APIRouter(dependencies=[Admin])
internal = APIRouter(prefix="/internal", dependencies=[Worker])

T = TypeVar("T", bound=m.Base)


# --- helpers -------------------------------------------------------------------


def get_or_404(session, model: type[T], id: uuid.UUID) -> T:
    obj = session.get(model, id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__tablename__[:-1]} not found")
    return obj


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


# --- sessions and users (auth.py) --------------------------------------------------


def _cookie_args(request: Request) -> dict:
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    return {"path": "/", "httponly": True, "samesite": "strict", "secure": https}


def _token(authorization: str | None) -> str | None:
    return authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else None


@router.post("/session", response_model=s.LoginOut, status_code=201)
def sign_in(body: s.LoginIn, session: SessionDep, request: Request, response: Response):
    """Signs in: returns a session token for the Authorization header and sets it as cookie for Grafana."""
    throttle = auth.Throttle(request.app.state.valkey, request.app.state.keys)
    if wait := throttle.blocked_for(body.username):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many failed sign-ins, try again later",
                            headers={"Retry-After": str(wait)})
    user = session.scalar(select(m.User).where(m.User.username == body.username))
    if not auth.check_password(user, body.password) or user.disabled:
        throttle.failed(body.username)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong username or password")
    throttle.succeeded(body.username)
    token = auth.create_session(session, user)
    session.commit()
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_HOURS * 3600, **_cookie_args(request))
    return {"token": token, "user": user}


@router.delete("/session", status_code=204)
def sign_out(request: Request, session: SessionDep,
             authorization: Annotated[str | None, Header()] = None) -> Response:
    """Ends the session of the bearer token and of the cookie, and removes the cookie. Needs neither."""
    for token in {_token(authorization), request.cookies.get(auth.COOKIE)}:
        auth.end_session(session, token)
    session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(auth.COOKIE, **_cookie_args(request))
    return response


@router.get("/session/check", status_code=204)
def check_session(request: Request, session: SessionDep) -> Response:
    """For nginx's auth_request in front of Grafana: 204 with X-Sindri-User for admins, 403 for
    other users (Grafana shows all statistics, and they have no access yet), 401 without a session."""
    found = auth.find_session(session, request.cookies.get(auth.COOKIE))
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "no valid session")
    if not found.user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed")
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"X-Sindri-User": found.user.username})


@router.get("/me", response_model=s.UserOut)
def me(found: CurrentSession):
    """The signed-in user. Works for every user, admin or not."""
    return found.user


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
    if password.lower() == user.username:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "password: must not be the username")
    user.password_hash = auth.hash_password(password)
    auth.end_user_sessions(session, user.id, keep=keep)


def _not_yourself(current: m.User, user: m.User, what: str) -> None:
    """Admins can't lock themselves out; another admin has to do it."""
    if user.id == current.id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"you can't {what} yourself")


@admin.get("/users", response_model=list[s.UserOut])
def list_users(session: SessionDep):
    return session.scalars(select(m.User).order_by(m.User.username)).all()


@admin.post("/users", response_model=s.UserOut, status_code=201)
def create_user(body: s.UserIn, session: SessionDep):
    user = m.User(id=uuid.uuid4(), **body.model_dump(exclude={"password"}), password_hash="")
    _set_password(session, user, body.password)
    session.add(user)
    commit(session, unique="username already exists")
    return user


@admin.get("/users/{id}", response_model=s.UserOut)
def get_user(id: uuid.UUID, session: SessionDep):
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


@admin.get("/organizations", response_model=list[s.OrganizationOut])
def list_organizations(session: SessionDep):
    return session.scalars(select(m.Organization).order_by(m.Organization.name)).all()


@admin.post("/organizations", response_model=s.OrganizationOut, status_code=201)
def create_organization(body: s.OrganizationIn, session: SessionDep):
    org = m.Organization(id=uuid.uuid4(), **body.model_dump())
    session.add(org)
    commit(session)
    return org


@admin.get("/organizations/{id}", response_model=s.OrganizationOut)
def get_organization(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Organization, id)


@admin.patch("/organizations/{id}", response_model=s.OrganizationOut)
def update_organization(id: uuid.UUID, body: s.OrganizationPatch, session: SessionDep):
    org = get_or_404(session, m.Organization, id)
    _no_nulls(body, "name", "description")
    apply(org, body)
    commit(session)
    return org


@admin.delete("/organizations/{id}", status_code=204)
def delete_organization(id: uuid.UUID, session: SessionDep):
    """Only empty organizations (no teams, no objects of their own); their jobs go with them."""
    return delete(session, get_or_404(session, m.Organization, id), "organization is not empty")


@admin.get("/teams", response_model=list[s.TeamOut])
def list_teams(session: SessionDep, organization: uuid.UUID | None = None):
    stmt = select(m.Team).order_by(m.Team.name)
    if organization is not None:
        stmt = stmt.where(m.Team.organization_id == organization)
    return session.scalars(stmt).all()


@admin.post("/teams", response_model=s.TeamOut, status_code=201)
def create_team(body: s.TeamIn, session: SessionDep):
    ref(session, m.Organization, body.organization_id, "organization_id")
    team = m.Team(id=uuid.uuid4(), **body.model_dump())
    session.add(team)
    commit(session)
    return team


@admin.get("/teams/{id}", response_model=s.TeamOut)
def get_team(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Team, id)


@admin.patch("/teams/{id}", response_model=s.TeamOut)
def update_team(id: uuid.UUID, body: s.TeamPatch, session: SessionDep):
    team = get_or_404(session, m.Team, id)
    _no_nulls(body, "name", "description")
    apply(team, body)
    commit(session)
    return team


@admin.delete("/teams/{id}", status_code=204)
def delete_team(id: uuid.UUID, session: SessionDep):
    """Only empty teams (no folders, templates or other objects); their jobs stay with the organization."""
    return delete(session, get_or_404(session, m.Team, id), "team is not empty")


def _no_nulls(body, *fields: str) -> None:
    for field in fields:
        if field in body.model_fields_set and getattr(body, field) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: can't be null")


def _owner(session, body: s.OwnerIn) -> dict:
    """organization_id and team_id for a new object, from its team or its organization."""
    if body.team_id is not None:
        team = ref(session, m.Team, body.team_id, "team_id")
        if body.organization_id is not None and body.organization_id != team.organization_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "organization_id: the team is in another organization")
        return {"organization_id": team.organization_id, "team_id": team.id}
    if body.organization_id is not None:
        ref(session, m.Organization, body.organization_id, "organization_id")
        return {"organization_id": body.organization_id, "team_id": None}
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "team_id or organization_id is required")


def _move_owner(session, obj, body: s.OwnerPatch) -> None:
    """Another team of the same organization, or the organization itself (team_id null)."""
    if "team_id" not in body.model_fields_set:
        return
    if body.team_id is not None:
        team = ref(session, m.Team, body.team_id, "team_id")
        if team.organization_id != obj.organization_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "team_id: in another organization")
    obj.team_id = body.team_id


def ref_in(session, model: type[T], id: uuid.UUID | None, field: str, organization_id: uuid.UUID) -> T | None:
    """Like ref(), and the object must belong to the organization: references never cross organizations."""
    obj = ref(session, model, id, field)
    if obj is not None and obj.organization_id != organization_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: in another organization")
    return obj


def _owned_filter(stmt, model, organization: uuid.UUID | None, team: uuid.UUID | None):
    if organization is not None:
        stmt = stmt.where(model.organization_id == organization)
    if team is not None:
        stmt = stmt.where(model.team_id == team)
    return stmt


# --- credentials -----------------------------------------------------------------


def _store_secrets(cred: m.Credential, key: bytes, secrets: dict[str, str]) -> None:
    secrets = {k: v for k, v in secrets.items() if v}
    if not (secrets.get("ssh_private_key") or secrets.get("password")):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "needs ssh_private_key or password")
    if "ssh_private_key" in secrets and "PRIVATE KEY" not in secrets["ssh_private_key"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "ssh_private_key is not a private key")
    cred.secret = crypto.encrypt(key, cred.id, secrets)
    cred.has_ssh_private_key = "ssh_private_key" in secrets
    cred.has_password = "password" in secrets
    cred.has_become_password = "become_password" in secrets


@admin.get("/credentials", response_model=list[s.CredentialOut])
def list_credentials(session: SessionDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None):
    """organization, team: only those owned by the organization (including its teams) or the team."""
    stmt = _owned_filter(select(m.Credential), m.Credential, organization, team)
    return session.scalars(stmt.order_by(m.Credential.name)).all()


@admin.post("/credentials", response_model=s.CredentialOut, status_code=201)
def create_credential(body: s.CredentialIn, session: SessionDep, request: Request):
    cred = m.Credential(id=uuid.uuid4(), name=body.name, kind=body.kind, username=body.username,
                        **_owner(session, body))
    _store_secrets(cred, request.app.state.settings.secret_key,
                   body.model_dump(include=set(crypto.SECRET_FIELDS)))
    session.add(cred)
    commit(session)
    return cred


@admin.get("/credentials/{id}", response_model=s.CredentialOut)
def get_credential(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Credential, id)


@admin.patch("/credentials/{id}", response_model=s.CredentialOut)
def update_credential(id: uuid.UUID, body: s.CredentialPatch, session: SessionDep, request: Request):
    cred = get_or_404(session, m.Credential, id)
    _move_owner(session, cred, body)
    apply(cred, body, skip=(*crypto.SECRET_FIELDS, "team_id"))
    changed = body.model_fields_set & set(crypto.SECRET_FIELDS)
    if changed:
        key = request.app.state.settings.secret_key
        secrets = crypto.decrypt(key, cred.id, cred.secret)
        for field in changed:
            secrets[field] = getattr(body, field)  # None clears it
        _store_secrets(cred, key, secrets)
    commit(session)
    return cred


@admin.delete("/credentials/{id}", status_code=204)
def delete_credential(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Credential, id))


# --- gateways --------------------------------------------------------------------


def _check_gateway_chain(session, gw: m.Gateway) -> None:
    seen, cur = {gw.id}, gw.via_id
    while cur is not None:
        if cur in seen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "via_id: gateway chain loops")
        seen.add(cur)
        cur = session.get(m.Gateway, cur).via_id


@admin.get("/gateways", response_model=list[s.GatewayOut])
def list_gateways(session: SessionDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None):
    """organization, team: only those owned by the organization (including its teams) or the team."""
    stmt = _owned_filter(select(m.Gateway), m.Gateway, organization, team)
    return session.scalars(stmt.order_by(m.Gateway.name)).all()


@admin.post("/gateways", response_model=s.GatewayOut, status_code=201)
def create_gateway(body: s.GatewayIn, session: SessionDep):
    owner = _owner(session, body)
    ref_in(session, m.Gateway, body.via_id, "via_id", owner["organization_id"])
    gw = m.Gateway(id=uuid.uuid4(), **{**body.model_dump(), **owner})
    session.add(gw)
    commit(session)
    return gw


@admin.get("/gateways/{id}", response_model=s.GatewayOut)
def get_gateway(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Gateway, id)


@admin.patch("/gateways/{id}", response_model=s.GatewayOut)
def update_gateway(id: uuid.UUID, body: s.GatewayPatch, session: SessionDep):
    gw = get_or_404(session, m.Gateway, id)
    if "via_id" in body.model_fields_set:
        ref_in(session, m.Gateway, body.via_id, "via_id", gw.organization_id)
    _move_owner(session, gw, body)
    apply(gw, body, skip=("team_id",))
    _check_gateway_chain(session, gw)
    commit(session)
    return gw


@admin.delete("/gateways/{id}", status_code=204)
def delete_gateway(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Gateway, id))


# --- inventories, hosts, groups ------------------------------------------------------


@admin.get("/inventories", response_model=list[s.InventoryOut])
def list_inventories(session: SessionDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None):
    """organization, team: only those owned by the organization (including its teams) or the team."""
    stmt = _owned_filter(select(m.Inventory), m.Inventory, organization, team)
    return session.scalars(stmt.order_by(m.Inventory.name)).all()


@admin.post("/inventories", response_model=s.InventoryOut, status_code=201)
def create_inventory(body: s.InventoryIn, session: SessionDep):
    inv = m.Inventory(**{**body.model_dump(), **_owner(session, body)})
    session.add(inv)
    commit(session)
    return inv


@admin.get("/inventories/{id}", response_model=s.InventoryOut)
def get_inventory(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Inventory, id)


@admin.patch("/inventories/{id}", response_model=s.InventoryOut)
def update_inventory(id: uuid.UUID, body: s.InventoryPatch, session: SessionDep):
    inv = get_or_404(session, m.Inventory, id)
    _move_owner(session, inv, body)
    apply(inv, body, skip=("team_id",))
    commit(session)
    return inv


@admin.delete("/inventories/{id}", status_code=204)
def delete_inventory(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Inventory, id))


def _in_inventory(session, model: type[T], inv_id: uuid.UUID, id: uuid.UUID) -> T:
    obj = get_or_404(session, model, id)
    if obj.inventory_id != inv_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__tablename__[:-1]} not found")
    return obj


def _check_refs(session, inv: m.Inventory, body) -> None:
    """A host's or group's credential and gateway must be in the inventory's organization."""
    if "credential_id" in body.model_fields_set or isinstance(body, s.In):
        ref_in(session, m.Credential, body.credential_id, "credential_id", inv.organization_id)
    if "gateway_id" in body.model_fields_set or isinstance(body, s.In):
        ref_in(session, m.Gateway, body.gateway_id, "gateway_id", inv.organization_id)


@admin.get("/inventories/{inv_id}/hosts", response_model=list[s.HostOut])
def list_hosts(inv_id: uuid.UUID, session: SessionDep):
    get_or_404(session, m.Inventory, inv_id)
    return session.scalars(select(m.Host).where(m.Host.inventory_id == inv_id).order_by(m.Host.name)).all()


@admin.post("/inventories/{inv_id}/hosts", response_model=s.HostOut, status_code=201)
def create_host(inv_id: uuid.UUID, body: s.HostIn, session: SessionDep):
    inv = get_or_404(session, m.Inventory, inv_id)
    _check_refs(session, inv, body)
    host = m.Host(inventory_id=inv_id, **body.model_dump())
    session.add(host)
    commit(session)
    return host


@admin.get("/inventories/{inv_id}/hosts/{id}", response_model=s.HostOut)
def get_host(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep):
    return _in_inventory(session, m.Host, inv_id, id)


@admin.patch("/inventories/{inv_id}/hosts/{id}", response_model=s.HostOut)
def update_host(inv_id: uuid.UUID, id: uuid.UUID, body: s.HostPatch, session: SessionDep):
    host = _in_inventory(session, m.Host, inv_id, id)
    _check_refs(session, host.inventory, body)
    apply(host, body)
    commit(session)
    return host


@admin.get("/inventories/{inv_id}/hosts/{id}/jobs", response_model=list[s.HostJobOut])
def host_jobs(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep,
              limit: Annotated[int, Query(ge=1, le=1000)] = 100):
    """Jobs this host took part in, newest first, with its results in each.

    Jobs appear once they're summarized, a few seconds after they finish.
    Delegated results count for the host a task runs for, as in the recap.
    """
    host = _in_inventory(session, m.Host, inv_id, id)
    rows = session.execute(
        select(m.JobHostSummary, m.Job).join(m.Job, m.Job.id == m.JobHostSummary.job_id)
        .where(m.Job.inventory_id == inv_id, m.JobHostSummary.host == host.name)
        .order_by(m.Job.created_at.desc()).limit(limit)).all()
    return [s.HostJobOut(**s.JobHostOut.model_validate(summary).model_dump(), job=s.JobOut.model_validate(job))
            for summary, job in rows]


@admin.delete("/inventories/{inv_id}/hosts/{id}", status_code=204)
def delete_host(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep):
    return delete(session, _in_inventory(session, m.Host, inv_id, id))


def _group_out(g: m.Group) -> s.GroupOut:
    return s.GroupOut(id=g.id, name=g.name, hosts=sorted(h.name for h in g.hosts),
                      children=sorted(c.name for c in g.children), vars=g.vars, priority=g.priority,
                      credential_id=g.credential_id, gateway_id=g.gateway_id)


def _set_members(session, group: m.Group, body) -> None:
    inv_id = group.inventory_id
    if body.hosts is not None and ("hosts" in body.model_fields_set or isinstance(body, s.In)):
        hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == inv_id,
                                                     m.Host.name.in_(body.hosts))).all()
        missing = set(body.hosts) - {h.name for h in hosts}
        if missing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"hosts: unknown {sorted(missing)}")
        group.hosts = list(hosts)
    if body.children is not None and ("children" in body.model_fields_set or isinstance(body, s.In)):
        children = session.scalars(select(m.Group).where(m.Group.inventory_id == inv_id,
                                                         m.Group.name.in_(body.children))).all()
        missing = set(body.children) - {c.name for c in children}
        if missing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"children: unknown {sorted(missing)}")
        group.children = list(children)
        _check_group_cycles(group)


def _check_group_cycles(group: m.Group) -> None:
    def walk(g: m.Group, path: tuple[uuid.UUID, ...]) -> None:
        for c in g.children:
            if c.id in path or c is group:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "children: group cycle")
            walk(c, path + (c.id,))
    walk(group, (group.id,))


@admin.get("/inventories/{inv_id}/groups", response_model=list[s.GroupOut])
def list_groups(inv_id: uuid.UUID, session: SessionDep):
    get_or_404(session, m.Inventory, inv_id)
    groups = session.scalars(select(m.Group).where(m.Group.inventory_id == inv_id).order_by(m.Group.name))
    return [_group_out(g) for g in groups]


@admin.post("/inventories/{inv_id}/groups", response_model=s.GroupOut, status_code=201)
def create_group(inv_id: uuid.UUID, body: s.GroupIn, session: SessionDep):
    inv = get_or_404(session, m.Inventory, inv_id)
    _check_refs(session, inv, body)
    group = m.Group(id=uuid.uuid4(), inventory_id=inv_id,
                    **body.model_dump(exclude={"hosts", "children"}))
    session.add(group)
    _set_members(session, group, body)
    commit(session)
    return _group_out(group)


@admin.get("/inventories/{inv_id}/groups/{id}", response_model=s.GroupOut)
def get_group(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep):
    return _group_out(_in_inventory(session, m.Group, inv_id, id))


@admin.patch("/inventories/{inv_id}/groups/{id}", response_model=s.GroupOut)
def update_group(inv_id: uuid.UUID, id: uuid.UUID, body: s.GroupPatch, session: SessionDep):
    group = _in_inventory(session, m.Group, inv_id, id)
    _check_refs(session, group.inventory, body)
    apply(group, body, skip=("hosts", "children"))
    _set_members(session, group, body)
    commit(session)
    return _group_out(group)


@admin.delete("/inventories/{inv_id}/groups/{id}", status_code=204)
def delete_group(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep):
    return delete(session, _in_inventory(session, m.Group, inv_id, id))


# --- projects --------------------------------------------------------------------


@admin.get("/projects", response_model=list[s.ProjectOut])
def list_projects(session: SessionDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None):
    """organization, team: only those owned by the organization (including its teams) or the team."""
    stmt = _owned_filter(select(m.Project), m.Project, organization, team)
    return session.scalars(stmt.order_by(m.Project.name)).all()


@admin.post("/projects", response_model=s.ProjectOut, status_code=201)
def create_project(body: s.ProjectIn, session: SessionDep):
    project = m.Project(**{**body.model_dump(), **_owner(session, body)})
    session.add(project)
    commit(session)
    return project


@admin.get("/projects/{id}", response_model=s.ProjectOut)
def get_project(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Project, id)


@admin.patch("/projects/{id}", response_model=s.ProjectOut)
def update_project(id: uuid.UUID, body: s.ProjectPatch, session: SessionDep):
    project = get_or_404(session, m.Project, id)
    _move_owner(session, project, body)
    apply(project, body, skip=("team_id",))
    commit(session)
    return project


@admin.delete("/projects/{id}", status_code=204)
def delete_project(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Project, id))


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


def _folder_out(session, f: m.Folder) -> s.FolderOut:
    count = session.scalar(select(func.count()).select_from(m.Template).where(m.Template.folder_id == f.id))
    return s.FolderOut(id=f.id, team_id=f.team_id, name=f.name, parent_id=f.parent_id,
                       path=_path(_folders(session), f.id), template_count=count)


@admin.get("/folders", response_model=list[s.FolderOut])
def list_folders(session: SessionDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None):
    """Folders, flat, sorted by path; clients build the trees (one per team) from parent_id.
    organization, team: only those of the organization's teams or of the team."""
    folders = _folders(session)
    teams = None
    if organization is not None:
        teams = set(session.scalars(select(m.Team.id).where(m.Team.organization_id == organization)))
    if team is not None:
        teams = {team} & teams if teams is not None else {team}
    counts = dict(session.execute(select(m.Template.folder_id, func.count()).group_by(m.Template.folder_id)).all())
    out = [s.FolderOut(id=f.id, team_id=f.team_id, name=f.name, parent_id=f.parent_id, path=_path(folders, f.id),
                       template_count=counts.get(f.id, 0))
           for f in folders.values() if teams is None or f.team_id in teams]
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
def create_folder(body: s.FolderIn, session: SessionDep):
    parent = ref(session, m.Folder, body.parent_id, "parent_id")
    f = m.Folder(id=uuid.uuid4(), name=body.name, parent_id=body.parent_id,
                 team_id=_place(session, body.team_id, parent, "parent_id"))
    session.add(f)
    commit(session)
    return _folder_out(session, f)


@admin.get("/folders/{id}", response_model=s.FolderOut)
def get_folder(id: uuid.UUID, session: SessionDep):
    return _folder_out(session, get_or_404(session, m.Folder, id))


@admin.patch("/folders/{id}", response_model=s.FolderOut)
def update_folder(id: uuid.UUID, body: s.FolderPatch, session: SessionDep):
    """Rename or move a folder. parent_id null moves it to its team's top level, team_id alone to
    another team's top level. Moving to another team takes its subfolders and templates along; the
    team must be in the same organization."""
    f = get_or_404(session, m.Folder, id)
    fields = body.model_fields_set
    _no_nulls(body, "name", "team_id")
    if "parent_id" in fields or "team_id" in fields:
        parent = None
        if "parent_id" in fields and body.parent_id is not None:
            parent = ref(session, m.Folder, body.parent_id, "parent_id")
            if body.parent_id in _subtree(_folders(session), f.id):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                    "parent_id: a folder can't move into itself or its subfolders")
        elif "parent_id" not in fields and body.team_id == f.team_id:
            parent = session.get(m.Folder, f.parent_id) if f.parent_id else None  # team unchanged: stays put
        team_id = _place(session, body.team_id if "team_id" in fields else (None if parent else f.team_id),
                         parent, "parent_id")
        if team_id != f.team_id:
            old, new = session.get(m.Team, f.team_id), session.get(m.Team, team_id)
            if old.organization_id != new.organization_id:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "team_id: in another organization")
            subtree = _subtree(_folders(session), f.id)
            session.execute(update(m.Folder).where(m.Folder.id.in_(subtree)).values(team_id=team_id))
            session.execute(update(m.Template).where(m.Template.folder_id.in_(subtree)).values(team_id=team_id))
        f.team_id, f.parent_id = team_id, parent.id if parent else None
    if "name" in fields:
        f.name = body.name
    commit(session)
    session.refresh(f)
    return _folder_out(session, f)


@admin.delete("/folders/{id}", status_code=204)
def delete_folder(id: uuid.UUID, session: SessionDep):
    """Only empty folders can be deleted, so no template disappears by accident."""
    f = get_or_404(session, m.Folder, id)
    if session.scalar(select(func.count()).select_from(m.Folder).where(m.Folder.parent_id == id)) or \
            session.scalar(select(func.count()).select_from(m.Template).where(m.Template.folder_id == id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "folder is not empty")
    return delete(session, f)


# --- templates and jobs ------------------------------------------------------------


def _templates_out(session, templates: list[m.Template]) -> list[s.TemplateOut]:
    """Templates with their folder path and their latest job."""
    folders = _folders(session)
    ids = [t.id for t in templates]
    last = {}
    if ids:
        rows = session.scalars(select(m.Job).where(m.Job.template_id.in_(ids))
                               .order_by(m.Job.template_id, m.Job.created_at.desc())
                               .ext(distinct_on(m.Job.template_id)))
        last = {j.template_id: j for j in rows}
    out = []
    for t in templates:
        o = s.TemplateOut.model_validate(t)
        o.folder_path = _path(folders, t.folder_id)
        o.last_job = s.LastJob.model_validate(last[t.id]) if t.id in last else None
        out.append(o)
    return out


def _check_template(session, t: m.Template) -> None:
    # Without autoflush, a conflicting change reaches the database only in
    # commit(), which turns it into a 409.
    with session.no_autoflush:
        _check_template_refs(session, t)


def _check_template_refs(session, t: m.Template) -> None:
    org = session.get(m.Team, t.team_id).organization_id
    ref_in(session, m.Project, t.project_id, "project_id", org)
    ref_in(session, m.Inventory, t.inventory_id, "inventory_id", org)
    names = set(session.scalars(select(m.Host.name).where(m.Host.inventory_id == t.inventory_id)))
    missing = set(t.delegate_hosts) - names
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"delegate_hosts: not in the inventory: {sorted(missing)}")


@admin.get("/templates", response_model=list[s.TemplateOut])
def list_templates(session: SessionDep,
                   folder: Annotated[str | None, Query(description='"top" or a folder id')] = None,
                   recursive: bool = False,
                   q: Annotated[str | None, Query(max_length=200)] = None,
                   organization: uuid.UUID | None = None, team: uuid.UUID | None = None):
    """Templates, by name. Without filters, all of them.

    folder: only templates in this folder ("top": not in any folder, with
    team: at that team's top level); recursive: also those in its subfolders.
    q: name or playbook contains q, case-insensitive. organization, team: only
    those of the organization's teams or of the team.
    """
    stmt = select(m.Template)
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
            ids = _subtree(_folders(session), fid) if recursive else {fid}
            stmt = stmt.where(m.Template.folder_id.in_(ids))
    if q:
        like = contains(q)
        stmt = stmt.where(m.Template.name.ilike(like, escape="\\") | m.Template.playbook.ilike(like, escape="\\"))
    templates = session.scalars(stmt).all()
    out = _templates_out(session, list(templates))
    return sorted(out, key=lambda t: ([n.casefold() for n in t.folder_path], t.name.casefold()))


@admin.post("/templates", response_model=s.TemplateOut, status_code=201)
def create_template(body: s.TemplateIn, session: SessionDep):
    folder = ref(session, m.Folder, body.folder_id, "folder_id")
    t = m.Template(**{**body.model_dump(), "team_id": _place(session, body.team_id, folder, "folder_id")})
    _check_template(session, t)
    session.add(t)
    commit(session)
    return _templates_out(session, [t])[0]


@admin.get("/templates/{id}", response_model=s.TemplateOut)
def get_template(id: uuid.UUID, session: SessionDep):
    return _templates_out(session, [get_or_404(session, m.Template, id)])[0]


@admin.patch("/templates/{id}", response_model=s.TemplateOut)
def update_template(id: uuid.UUID, body: s.TemplatePatch, session: SessionDep):
    """folder_id moves the template into that folder (and its team); folder_id null to its team's top
    level; team_id alone (or with folder_id null) to another team's top level."""
    t = get_or_404(session, m.Template, id)
    fields = body.model_fields_set
    _no_nulls(body, "team_id")
    if "folder_id" in fields or "team_id" in fields:
        folder = ref(session, m.Folder, body.folder_id, "folder_id") if "folder_id" in fields else None
        if "folder_id" not in fields and body.team_id == t.team_id and t.folder_id:
            folder = session.get(m.Folder, t.folder_id)  # team unchanged: stays in its folder
        t.team_id = _place(session, body.team_id if "team_id" in fields else (None if folder else t.team_id),
                           folder, "folder_id")
        t.folder_id = folder.id if folder else None
    apply(t, body, skip=("folder_id", "team_id"))
    _check_template(session, t)
    commit(session)
    return _templates_out(session, [t])[0]


@admin.delete("/templates/{id}", status_code=204)
def delete_template(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Template, id))


@admin.post("/templates/{id}/launch", response_model=s.JobOut, status_code=201)
def launch(id: uuid.UUID, body: s.LaunchIn, session: SessionDep, request: Request, current: AdminUser):
    """Creates a pending job and puts it on the queue."""
    t = get_or_404(session, m.Template, id)
    job = m.Job(id=uuid.uuid4(), template_id=t.id, template_name=t.name, inventory_id=t.inventory_id,
                organization_id=t.team.organization_id, team_id=t.team_id,
                launched_by_id=current.id, launched_by=current.username,
                limit=body.limit if body.limit is not None else t.limit,
                extra_vars={**t.extra_vars, **body.extra_vars})
    session.add(job)
    commit(session)
    queue.enqueue(request.app.state.valkey, request.app.state.keys, str(job.id))
    return job


@admin.get("/jobs", response_model=list[s.JobOut])
def list_jobs(session: SessionDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None):
    """The newest 200; organization, team: only those of the organization or the team."""
    stmt = _owned_filter(select(m.Job), m.Job, organization, team)
    return session.scalars(stmt.order_by(m.Job.created_at.desc()).limit(200)).all()


@admin.get("/jobs/{id}", response_model=s.JobOut)
def get_job(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Job, id)


FINISHED = ("successful", "failed", "error", "canceled")


# Headers that stay in filtered output, so it still reads like Ansible's.
FRAME_EVENTS = ("playbook_on_start", "playbook_on_play_start", "playbook_on_stats")


class EventFilter:
    """Filters for job output: ?host=web1&status=failed&status=unreachable&task=deploy.

    Matching results are kept, and so are the task headers of the tasks they
    belong to and the play headers and recap, so the output keeps its shape.
    """

    def __init__(self, host: Annotated[str | None, Query(max_length=253)] = None,
                 status: Annotated[list[s.EventStatus] | None, Query()] = None,
                 task: Annotated[str | None, Query(max_length=200)] = None) -> None:
        self.host, self.status, self.task = host, status, task

    def __bool__(self) -> bool:
        return bool(self.host or self.status or self.task)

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
        matching_tasks = select(e.task_uuid).where(*match, e.task_uuid.is_not(None))
        return and_(e.job_id == job_id, or_(
            and_(*match),
            and_(e.event == "playbook_on_task_start", e.task_uuid.in_(matching_tasks)),
            e.event.in_(FRAME_EVENTS),
        ))


EventFilterDep = Annotated[EventFilter, Depends()]


@admin.get("/jobs/{id}/events", response_model=list[s.JobEventOut])
def list_events(id: uuid.UUID, session: SessionDep, filters: EventFilterDep,
                after: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=1000)] = 500):
    get_or_404(session, m.Job, id)
    return session.scalars(select(m.JobEvent).where(filters.where(id), m.JobEvent.counter > after)
                           .order_by(m.JobEvent.counter).limit(limit)).all()


def _summary(session, job: m.Job):
    """Stored summaries of a summarized job, computed from its events otherwise."""
    if job.summarized_at is not None:
        return None
    return summaries.compute(session, job.id)


@admin.get("/jobs/{id}/hosts", response_model=list[s.JobHostOut])
def job_hosts(id: uuid.UUID, session: SessionDep):
    """Results per host, as in the recap. Live while the job runs."""
    job = get_or_404(session, m.Job, id)
    if (live := _summary(session, job)) is not None:
        return [s.JobHostOut(host=host, **vars(h), duration=h.duration) for host, h in sorted(live.hosts.items())]
    return session.scalars(select(m.JobHostSummary).where(m.JobHostSummary.job_id == id)
                           .order_by(m.JobHostSummary.host)).all()


@admin.get("/jobs/{id}/tasks", response_model=list[s.JobTaskOut])
def job_tasks(id: uuid.UUID, session: SessionDep):
    """Results and durations per task, in the order the tasks started. Live while the job runs."""
    job = get_or_404(session, m.Job, id)
    if (live := _summary(session, job)) is not None:
        return [s.JobTaskOut(**{**vars(t), "hosts": len(t.hosts)}) for t in live.tasks]
    return session.scalars(select(m.JobTaskStat).where(m.JobTaskStat.job_id == id)
                           .order_by(m.JobTaskStat.started_at.nulls_last(), m.JobTaskStat.id)).all()


@admin.get("/jobs/{id}/events/stream")
def stream_events(id: uuid.UUID, request: Request, session: SessionDep, filters: EventFilterDep,
                  last_event_id: Annotated[int | None, Header()] = None,
                  after: Annotated[int, Query(ge=0)] = 0):
    """Server-sent events: stored events as they arrive, then "end" with the job's status.

    Reads from PostgreSQL, so it works with any number of API instances.
    Resumes after Last-Event-ID (the event counter) on reconnect. Takes the
    same filters as the event list.
    """
    get_or_404(session, m.Job, id)
    sessions = request.app.state.sessions
    start = last_event_id if last_event_id is not None else after

    def generate():
        last, idle, deadline = start, 0.0, None
        while True:
            with sessions() as db:
                events = db.scalars(select(m.JobEvent).where(filters.where(id), m.JobEvent.counter > last)
                                    .order_by(m.JobEvent.counter).limit(500)).all()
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

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- internal: worker --------------------------------------------------------------


@internal.post("/jobs/{id}/start", response_model=s.JobOut)
def start_job(id: uuid.UUID, body: s.StartIn, session: SessionDep):
    """A worker took the job. Refused unless the job is still pending."""
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is {job.status}")
    job.status, job.worker, job.started_at = "running", body.worker, datetime.now(UTC)
    commit(session)
    return job


@internal.post("/jobs/{id}/certificate", response_model=s.CertificateOut)
def job_certificate(id: uuid.UUID, body: s.CertificateIn, session: SessionDep, request: Request):
    """Sign the job's gateway key. Once per job, while it runs, and only for
    destinations in the job's inventory."""
    settings = request.app.state.settings
    if settings.ca_key is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "no CA configured (SINDRI_CA_KEY)")
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is {job.status}")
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
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"destinations not in the job's inventory: {outside}")
    destinations = sorted(set(body.destinations))
    validity = timedelta(hours=settings.cert_validity_hours)
    try:
        cert = certs.sign(certs.load_ca(settings.ca_key), body.public_key, str(job.id), destinations, validity)
    except certs.CertError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    job.certificate_issued_at = datetime.now(UTC)
    commit(session)
    return s.CertificateOut(certificate=cert, key_id=certs.key_id(str(job.id), destinations),
                            valid_before=job.certificate_issued_at + validity)


@internal.post("/jobs/{id}/finish", response_model=s.JobOut)
def finish_job(id: uuid.UUID, body: s.FinishIn, session: SessionDep):
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status not in ("pending", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is already {job.status}")
    job.status, job.rc, job.ee_digest = body.status, body.rc, body.ee_digest
    job.scope, job.error, job.event_count = body.scope, body.error, body.event_count
    job.finished_at = datetime.now(UTC)
    commit(session)
    return job


@internal.get("/jobs/{id}/spec")
def job_spec(id: uuid.UUID, session: SessionDep, request: Request) -> dict:
    """The job spec v1, with decrypted credentials. Only for the worker."""
    job = get_or_404(session, m.Job, id)
    try:
        return jobspec.build(session, job, request.app.state.settings.secret_key)
    except jobspec.SpecError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None


router.include_router(admin)
router.include_router(internal)
