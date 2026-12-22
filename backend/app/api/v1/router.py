"""Version 1 API router: wires every module's endpoints under /api/v1."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    assessment,
    auth,
    curriculum,
    datasets,
    health,
    labs,
    learning,
    projects,
    tutor,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(curriculum.router)
api_router.include_router(learning.router)
api_router.include_router(assessment.router)
api_router.include_router(tutor.router)
api_router.include_router(labs.router)
api_router.include_router(datasets.router)
api_router.include_router(projects.router)
api_router.include_router(admin.router)
