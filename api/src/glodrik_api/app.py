# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""FastAPI application.

Authentication: users send their session's token (auth.py) as a bearer token,
the worker sends the worker token. What a user may do comes from their grants
(access.py); system admins may do everything.
"""

from __future__ import annotations

import hmac
import logging
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from . import (
    audit,
    auth,
    commit_status,
    dates,
    metricpoints,
    metrics_store,
    notifications,
    oidc,
    references,
    settings_store,
    telemetry,
    topology,
    valkeyurl,
)
from .access import Access
from .auth import find_session
from .models import User, UserSession
from .settings import Settings

log = logging.getLogger("glodrik.api")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    dates.configure(settings.date_format)
    references.install()  # before audit: a refused commit records nothing
    audit.install()
    notifications.install()
    commit_status.install()
    engine = create_engine(settings.database_url, pool_pre_ping=True)

    from . import commands, environments, galaxy, library, updates
    from .dispatch import Dispatcher
    from .events import EventStore
    from .lifecycle import Reaper
    from .queue import Keys, ensure_groups
    from .schedules import Scheduler
    from .summaries import Maintenance
    from .topology import Heartbeat

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ensure_groups(app.state.valkey, app.state.keys)
        environments.ensure_all_built_in(app.state.sessions, settings.management_ee)
        commands.ensure_all(app.state.sessions)
        store = EventStore(app.state.valkey, app.state.keys, app.state.sessions)
        store.start()
        threads: list = [store]
        if settings.maintenance_interval > 0:
            app.state.maintenance = Maintenance(
                app.state.sessions,
                app.state.settings.event_retention_days,
                settings.maintenance_interval,
                settings,
            )
            threads.append(app.state.maintenance)
            threads[-1].start()
        threads.append(settings_store.Watcher(app.state))
        threads[-1].start()
        threads.append(Reaper(app.state.sessions, app.state.valkey, app.state.keys))
        threads[-1].start()
        threads.append(app.state.dispatcher)
        app.state.dispatcher.start()
        if settings.scheduler_interval > 0:
            threads.append(app.state.scheduler)
            app.state.scheduler.start()
        if settings.update_interval > 0:
            threads.append(updates.Updater(app.state, settings.update_interval))
            threads[-1].start()
        if settings.notification_interval > 0:
            threads.append(app.state.sender)
            app.state.sender.start()
            if not app.state.settings.public_url:
                notifications.log.warning("GLODRIK_URL isn't set: notification mails have no links to the job")
        # Glodrik's metrics store: every component's points through Valkey, written and kept up by the API.
        metrics_store.ensure_schema(app.state.metrics_engine)
        metrics = metrics_store.Store(app.state.metrics_engine)
        metricpoints.set_sink(metrics_store.push(app.state.valkey, settings.valkey_prefix))
        threads.append(metrics_store.Writer(metrics, app.state.valkey, settings.valkey_prefix))
        threads[-1].start()
        threads.append(
            metrics_store.Keeper(
                metrics,
                app.state.valkey,
                settings.valkey_prefix,
                topology.INSTANCE,
                sample_engine=engine,
                retention=lambda: {
                    "s15": app.state.settings.metrics_retention_15s_days,
                    "m1": app.state.settings.metrics_retention_1m_days,
                    "h1": app.state.settings.metrics_retention_1h_days,
                },
                interval=metricpoints.interval(),
            )
        )
        threads[-1].start()
        heartbeat = Heartbeat(app.state.valkey, app.state.keys, list(threads), app.state.sessions)
        heartbeat.start()
        threads.append(heartbeat)
        yield
        for thread in threads:
            thread.stop()
        for thread in threads:
            thread.join(5)

    app = FastAPI(title="Glodrik", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.metrics_engine = metrics_store.engine_for(engine)
    app.state.sessions = sessionmaker(engine, expire_on_commit=False)
    app.state.valkey = valkeyurl.connect(settings.valkey_url)
    app.state.keys = Keys(settings.valkey_prefix)
    app.state.dispatcher = Dispatcher(
        app.state.sessions,
        app.state.valkey,
        app.state.keys,
        settings.worker_offline_seconds,
        settings.no_worker_timeout_seconds,
    )
    app.state.scheduler = Scheduler(app.state, settings.scheduler_interval or 15.0)
    app.state.sender = notifications.Sender(app.state, settings.notification_interval or 5.0)
    app.state.oidc = oidc.Provider(settings.oidc, f"{settings.public_url}/api/oidc/callback") if settings.oidc else None
    app.state.maintenance = None
    telemetry.instrument_app(app, engine)
    settings_store.reload(app.state)  # the settings page's values on top of the environment's

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        """An id per request: the audit log's entries of one request share it; the response names it, and the version
        of the API instance that answered (the web UI offers to reload when it's another than its own)."""
        request.state.request_id = uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-Id"] = request.state.request_id
        response.headers["X-Glodrik-Version"] = topology.version()
        return response

    from . import external, project_archives, routes, search, settings_routes, testruns

    app.include_router(routes.router)
    app.include_router(external.router)
    app.include_router(testruns.router)
    app.include_router(environments.router)
    app.include_router(library.router)
    app.include_router(project_archives.router)
    app.include_router(galaxy.router)
    app.add_exception_handler(galaxy.GalaxyProblem, galaxy.problem_response)
    app.add_exception_handler(DBAPIError, database_error)
    app.include_router(search.router)
    app.include_router(settings_routes.router)
    app.include_router(updates.router)
    return app


def database_away(exc: DBAPIError) -> bool:
    """Whether the database couldn't be reached or ended the connection, as while another server becomes the primary:
    no SQLSTATE (no connection), or one of the classes 08 (connection) and 57P (shutdown, starting up). Or it only
    reads (25006): it has just become a replica."""
    state = getattr(exc.orig, "sqlstate", None)
    if state is None:
        return exc.connection_invalidated or isinstance(exc, OperationalError)
    return state.startswith(("08", "57P")) or state == "25006"


def database_error(_request: Request, exc: Exception) -> JSONResponse:
    """503 while the database is away: clients and workers try again, and a load balancer asks another host."""
    if not isinstance(exc, DBAPIError) or not database_away(exc):
        raise exc
    log.warning("the database can't be reached: %s", str(exc.orig).strip().splitlines()[0] if exc.orig else exc)
    return JSONResponse({"detail": "The database can't be reached at the moment"}, status_code=503)


# --- dependencies ------------------------------------------------------------


def request_info(request: Request) -> dict:
    """Where a request came from, for the audit log. X-Forwarded-For is kept as received (nginx adds the
    client's address), next to the peer address, which is nginx's in a deployment."""

    def cut(v: str | None, n: int) -> str | None:
        return v[:n] if v else None

    return {
        "request_id": getattr(request.state, "request_id", None),
        "source": cut(request.client.host if request.client else None, 64),
        "forwarded_for": cut(request.headers.get("x-forwarded-for"), 255),
        "user_agent": cut(request.headers.get("user-agent"), 255),
    }


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as session:
        session.info["request"] = request_info(request)
        yield session


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "missing bearer token", headers={"WWW-Authenticate": "Bearer"}
        )
    return authorization.removeprefix("Bearer ")


def _is_worker(request: Request, token: str) -> bool:
    return hmac.compare_digest(token, request.app.state.settings.worker_token)


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def current_session(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> UserSession | auth.TokenSession:
    """The signed-in user's session, from the bearer token or the UI's session cookie: 401 without a valid one,
    403 for the worker token. A cookie-signed change needs the UI's request header (auth.CSRF_HEADER)."""
    cookie = request.cookies.get(auth.SESSION_COOKIE)
    if not authorization and cookie:
        if request.method not in SAFE_METHODS and not request.headers.get(auth.CSRF_HEADER):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"missing the {auth.CSRF_HEADER} header")
        token = cookie
    else:
        token = _bearer(authorization)
    found = find_session(session, token) or auth.find_api_token(session, token)
    if found is None:
        if _is_worker(request, token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed")
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "invalid or expired session", headers={"WWW-Authenticate": "Bearer"}
        )
    session.info["actor"] = audit.user(found.user)
    return found


def require_admin(found: Annotated[UserSession | auth.TokenSession, Depends(current_session)]) -> User:
    if not found.user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed")
    return found.user


def require_worker(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    token = _bearer(authorization)
    if not _is_worker(request, token):
        # A user's token isn't the worker's: 403 for a valid session, 401 otherwise.
        with request.app.state.sessions() as session:
            known = find_session(session, token) is not None
        if known:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token", headers={"WWW-Authenticate": "Bearer"})


def get_access(
    found: Annotated[UserSession | auth.TokenSession, Depends(current_session)],
    session: Annotated[Session, Depends(get_session)],
) -> Access:
    return Access(session, found.user)


SessionDep = Annotated[Session, Depends(get_session)]
CurrentSession = Annotated[UserSession | auth.TokenSession, Depends(current_session)]
AdminUser = Annotated[User, Depends(require_admin)]  # system admins
AccessDep = Annotated[Access, Depends(get_access)]
SignedIn = Depends(current_session)
Worker = Depends(require_worker)


def health(request: Request) -> dict:
    out = {}
    try:
        with request.app.state.engine.connect() as c:
            c.execute(text("select 1"))
        out["database"] = "ok"
    except Exception as e:  # noqa: BLE001 - reported, not raised
        out["database"] = f"error: {type(e).__name__}"
    try:
        request.app.state.valkey.ping()
        out["valkey"] = "ok"
    except Exception as e:  # noqa: BLE001 - reported, not raised
        out["valkey"] = f"error: {type(e).__name__}"
    return out
