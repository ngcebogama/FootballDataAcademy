"""Dataset registry contracts."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class DatasetOut(ORMModel):
    id: uuid.UUID
    slug: str
    name: str
    description: str
    format: str
    file_name: str
    size_bytes: int
    row_count: int
    column_count: int
    columns: list[Any] = Field(default_factory=list)
    is_public: bool
    tags: list[Any] = Field(default_factory=list)
    version: int
    created_at: datetime
    updated_at: datetime


class DatasetPreview(BaseModel):
    dataset_id: uuid.UUID
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int
    offset: int
    limit: int


class DatasetUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    is_public: bool | None = None
    tags: list[str] | None = None


class DatasetProfile(BaseModel):
    dataset_id: uuid.UUID
    row_count: int
    column_count: int
    columns: list[dict[str, Any]]
    numeric_summary: dict[str, Any] = Field(default_factory=dict)
    missing_cells: int = 0
    duplicate_rows: int = 0
