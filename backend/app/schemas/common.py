"""Shared schema primitives."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class IdResponse(BaseModel):
    id: uuid.UUID


class StatusResponse(BaseModel):
    status: str
    detail: str = ""


class ApiInfo(ORMModel):
    name: str
    version: str
    environment: str


class HealthResponse(BaseModel):
    status: str
    database: str
    version: str
    ai_provider: str
    time: datetime
