# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The settings page's API (docs: design/settings.md): installation-wide settings for system admins."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from . import oidc, settings_store
from .app import AdminUser, SessionDep, SignedIn
from .settings import BY_KEY, OidcSettings, env_values

router = APIRouter(prefix="/api")
admin = APIRouter(dependencies=[SignedIn])


class SettingOut(BaseModel):
    key: str
    env: str  # the variable that sets (and locks) it
    source: str  # environment, settings or default
    value: Any = None  # a secret's is never returned
    set: bool  # it has a value (a secret: one is stored)
    default: Any = None


class SettingsOut(BaseModel):
    settings: list[SettingOut]


class SsoCheckIn(BaseModel):
    """The provider to check: the form's issuer and CA (None: the CA as saved)."""

    issuer: str = Field(max_length=1024)
    ca: str | None = Field(default=None, max_length=200_000)


class SsoCheckOut(BaseModel):
    issuer: str
    authorization_endpoint: str
    token_endpoint: str


@admin.get("/settings", response_model=SettingsOut)
def get_settings(request: Request, session: SessionDep, _: AdminUser):
    """Every installation-wide setting with its value and where it comes from."""
    return {"settings": settings_store.describe(request.app.state, session)}


@admin.patch("/settings", response_model=SettingsOut)
def update_settings(body: dict[str, Any], request: Request, session: SessionDep, _: AdminUser):
    """Changes settings: {key: value}, null or "" back to the default; a secret left out stays. Refused for one the
    environment sets, and for a configuration that wouldn't work (single sign-on without its client)."""
    try:
        settings_store.save(request.app.state, session, body)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    return {"settings": settings_store.describe(request.app.state, session)}


@admin.post("/settings/sso-check", response_model=SsoCheckOut)
def check_sso(body: SsoCheckIn, request: Request, _: AdminUser):
    """Whether the provider answers at the issuer with a usable configuration, before it's saved."""
    try:
        issuer = BY_KEY["oidc_issuer"].check(body.issuer)
        ca = (
            BY_KEY["oidc_ca"].check(body.ca)
            if body.ca is not None
            else (
                env_values().get("oidc_ca")
                or (request.app.state.settings.oidc.ca if request.app.state.settings.oidc else None)
            )
        )
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    if not issuer:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "the issuer is empty")
    provider = oidc.Provider(OidcSettings(issuer=issuer, client_id="-", client_secret="-", ca=ca), "")  # noqa: S106
    try:
        meta = provider.metadata()
    except oidc.OidcError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    return {
        "issuer": issuer,
        "authorization_endpoint": meta["authorization_endpoint"],
        "token_endpoint": meta["token_endpoint"],
    }


router.include_router(admin)
