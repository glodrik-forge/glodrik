"""API routes."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from .app import Admin, health

router = APIRouter(prefix="/api")


@router.get("/health")
def get_health(request: Request, response: Response) -> dict:
    """No authentication: for load balancers and the dev script."""
    result = health(request)
    if any(v != "ok" for v in result.values()):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@router.get("/me", dependencies=[Admin])
def me() -> dict:
    return {"role": "admin"}
