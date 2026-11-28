"""Probes for Azure Container Apps: liveness (the process answers) and readiness (Azure services are ready)."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import RegistryDep
from app.core.errors import ServiceUnavailableError
from app.schemas.errors import ErrorResponse

router = APIRouter(prefix="/health", tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


@router.get("/live", response_model=HealthResponse, summary="Liveness probe")
async def live() -> HealthResponse:
    return HealthResponse()


@router.get(
    "/ready",
    response_model=HealthResponse,
    summary="Readiness probe",
    responses={503: {"model": ErrorResponse, "description": "Azure services are not ready."}},
)
async def ready(registry: RegistryDep) -> HealthResponse:
    # Tries to create the services again when the last attempt failed long enough ago
    await registry.get()
    if not registry.ready:
        raise ServiceUnavailableError()
    return HealthResponse()
