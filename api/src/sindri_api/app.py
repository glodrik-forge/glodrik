"""FastAPI application.

Authentication for now: one admin token for users of the API, and one worker
token for the worker's internal endpoints. Both are bearer tokens. Real users
come later.
"""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

import valkey
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from .settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = create_engine(settings.database_url, pool_pre_ping=True)

    from .events import EventStore
    from .queue import Keys, ensure_groups
    from .summaries import Maintenance

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ensure_groups(app.state.valkey, app.state.keys)
        store = EventStore(app.state.valkey, app.state.keys, app.state.sessions)
        store.start()
        threads = [store]
        if settings.maintenance_interval > 0:
            threads.append(Maintenance(app.state.sessions, settings.event_retention_days,
                                       settings.maintenance_interval))
            threads[-1].start()
        yield
        for thread in threads:
            thread.stop()
        for thread in threads:
            thread.join(5)

    app = FastAPI(title="Sindri", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessions = sessionmaker(engine, expire_on_commit=False)
    app.state.valkey = valkey.Valkey.from_url(settings.valkey_url)
    app.state.keys = Keys(settings.valkey_prefix)

    from . import routes
    app.include_router(routes.router)
    return app


# --- dependencies ------------------------------------------------------------


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as session:
        yield session


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    return authorization.removeprefix("Bearer ")


def _role(request: Request, authorization: str | None) -> str:
    """401 for a missing or unknown token; the role of a known one."""
    token, settings = _bearer(authorization), request.app.state.settings
    # Compare against both, so timing doesn't tell which one nearly matched.
    roles = [r for r, t in (("admin", settings.admin_token), ("worker", settings.worker_token))
             if hmac.compare_digest(token, t)]
    if not roles:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token", headers={"WWW-Authenticate": "Bearer"})
    return roles[0]


def require_admin(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    if _role(request, authorization) != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed")


def require_worker(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    if _role(request, authorization) != "worker":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed")


SessionDep = Annotated[Session, Depends(get_session)]
Admin = Depends(require_admin)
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
    except Exception as e:  # noqa: BLE001
        out["valkey"] = f"error: {type(e).__name__}"
    return out
