"""Liveness (`/health`) and readiness (`/health/ready`) endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_database_probe
from app.api.schemas.health import HealthResponse, ReadinessResponse
from app.domain.errors import DependencyUnavailableError
from app.services.ports import DatabaseProbe

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def ready(
    probe: Annotated[DatabaseProbe, Depends(get_database_probe)], response: Response
) -> ReadinessResponse:
    try:
        await probe.ping()
    except DependencyUnavailableError as error:
        logger.warning("Readiness check failed: %s", error.dependency, exc_info=error)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="unavailable", checks={"db": "unavailable"})
    return ReadinessResponse(status="ready", checks={"db": "ok"})
