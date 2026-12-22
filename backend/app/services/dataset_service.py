"""Dataset registry: plug-and-play format adapters, profiling and access control."""
from __future__ import annotations

import hashlib
import io
import json
import math
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BadRequest, NotFound, PayloadTooLarge, PermissionDenied
from app.integrations.storage import get_storage
from app.models.dataset import Dataset
from app.services import audit_service


def slugify_slug(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "-" for ch in value.lower())
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned.strip("-")[:120] or "dataset"


def clean_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, bool):
        return value
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, (int, float, str)):
        return value
    return str(value)


class DatasetAdapter(Protocol):
    format: str

    def load(self, data: bytes) -> pd.DataFrame: ...


class CsvAdapter:
    format = "csv"

    def load(self, data: bytes) -> pd.DataFrame:
        return pd.read_csv(io.BytesIO(data))


class JsonAdapter:
    format = "json"

    def load(self, data: bytes) -> pd.DataFrame:
        payload = json.loads(data.decode("utf-8", errors="replace"))
        if isinstance(payload, dict):
            list_values = [v for v in payload.values() if isinstance(v, list)]
            payload = list_values[0] if list_values else [payload]
        if not isinstance(payload, list):
            raise BadRequest("JSON datasets must be an array of records or an object.")
        return pd.json_normalize(payload)


class NdjsonAdapter:
    format = "ndjson"

    def load(self, data: bytes) -> pd.DataFrame:
        return pd.read_json(io.BytesIO(data), lines=True)


ADAPTERS: dict[str, DatasetAdapter] = {
    "csv": CsvAdapter(),
    "json": JsonAdapter(),
    "ndjson": NdjsonAdapter(),
}
EXTENSION_MAP = {"csv": "csv", "json": "json", "ndjson": "ndjson", "jsonl": "ndjson"}


def get_adapter(fmt: str) -> DatasetAdapter:
    adapter = ADAPTERS.get(fmt.lower())
    if adapter is None:
        raise BadRequest(
            f"Unsupported dataset format '{fmt}'. Supported: {', '.join(sorted(ADAPTERS))}."
        )
    return adapter


@dataclass
class ProfiledDataset:
    row_count: int
    column_count: int
    columns: list[dict[str, Any]]
    profile: dict[str, Any]


def profile_frame(frame: pd.DataFrame) -> ProfiledDataset:
    columns: list[dict[str, Any]] = []
    for name in frame.columns:
        series = frame[name]
        samples = [clean_value(v) for v in series.dropna().head(3).tolist()]
        columns.append(
            {
                "name": str(name),
                "dtype": str(series.dtype),
                "non_null": int(series.notna().sum()),
                "null_count": int(series.isna().sum()),
                "unique_count": int(series.nunique(dropna=True)),
                "sample": samples,
            }
        )
    numeric = frame.select_dtypes(include="number")
    numeric_summary: dict[str, Any] = {}
    if not numeric.empty:
        described = numeric.describe().to_dict()
        numeric_summary = {
            str(column): {stat: clean_value(value) for stat, value in stats.items()}
            for column, stats in described.items()
        }
    profile = {
        "row_count": int(len(frame)),
        "column_count": int(len(frame.columns)),
        "missing_cells": int(frame.isna().sum().sum()),
        "duplicate_rows": int(frame.duplicated().sum()),
        "numeric_summary": numeric_summary,
    }
    return ProfiledDataset(
        row_count=int(len(frame)),
        column_count=int(len(frame.columns)),
        columns=columns,
        profile=profile,
    )


def list_datasets(
    db: Session, *, user_id: uuid.UUID | None, can_read_all: bool = False
) -> list[Dataset]:
    stmt = select(Dataset).order_by(Dataset.created_at.desc())
    if not can_read_all:
        stmt = stmt.where(
            (Dataset.is_public.is_(True)) | (Dataset.owner_id == user_id)
        )
    return list(db.scalars(stmt))


def get_dataset(db: Session, dataset_id: uuid.UUID) -> Dataset:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise NotFound("Dataset not found.")
    return dataset


def assert_can_read(dataset: Dataset, *, user_id: uuid.UUID | None, can_read_all: bool) -> None:
    if can_read_all or dataset.is_public or dataset.owner_id == user_id:
        return
    raise PermissionDenied("You do not have access to this dataset.")


def create_dataset(
    db: Session,
    *,
    file_name: str,
    data: bytes,
    name: str,
    description: str = "",
    owner_id: uuid.UUID | None = None,
    is_public: bool = True,
    tags: list[str] | None = None,
    slug: str | None = None,
    request: Any = None,
    settings: Settings | None = None,
) -> Dataset:
    settings = settings or get_settings()
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLarge(
            f"Dataset exceeds the {settings.max_upload_mb} MB upload limit."
        )
    if not data:
        raise BadRequest("The uploaded file is empty.")
    extension = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    fmt = EXTENSION_MAP.get(extension)
    if fmt is None:
        raise BadRequest(
            f"Unsupported file type '.{extension}'. Supported: {', '.join(sorted(EXTENSION_MAP))}."
        )
    adapter = get_adapter(fmt)
    try:
        frame = adapter.load(data)
    except BadRequest:
        raise
    except Exception as exc:  # noqa: BLE001 - pandas raises many types
        raise BadRequest(f"Could not parse the file as {fmt}: {exc}") from exc

    profiled = profile_frame(frame)
    checksum = hashlib.sha256(data).hexdigest()
    dataset_id = uuid.uuid4()
    safe_name = slugify_slug(Path(file_name).stem if "." in file_name else file_name)
    storage_key = f"datasets/{dataset_id}/{safe_name}.{extension}"
    get_storage(settings).put(
        storage_key, data, content_type="text/csv" if fmt == "csv" else "application/json"
    )

    base_slug = slug or slugify_slug(name)
    candidate, suffix = base_slug, 2
    while db.scalar(select(Dataset).where(Dataset.slug == candidate)):
        candidate = f"{base_slug}-{suffix}"
        suffix += 1

    dataset = Dataset(
        id=dataset_id,
        slug=candidate,
        name=name[:200],
        description=description,
        format=fmt,
        storage_key=storage_key,
        file_name=file_name[:255],
        size_bytes=len(data),
        row_count=profiled.row_count,
        column_count=profiled.column_count,
        columns=profiled.columns,
        profile=profiled.profile,
        checksum_sha256=checksum,
        is_public=is_public,
        owner_id=owner_id,
        tags=tags or [],
        version=1,
    )
    db.add(dataset)
    db.flush()
    audit_service.record(
        db,
        action="datasets.created",
        actor_id=owner_id,
        resource_type="dataset",
        resource_id=dataset.id,
        metadata={
            "slug": dataset.slug,
            "format": fmt,
            "rows": profiled.row_count,
            "columns": profiled.column_count,
        },
        request=request,
    )
    return dataset


def preview_dataset(
    db: Session, dataset: Dataset, *, offset: int = 0, limit: int = 25, settings: Settings | None = None
) -> dict[str, Any]:
    settings = settings or get_settings()
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    data = get_storage(settings).get(dataset.storage_key)
    frame = get_adapter(dataset.format).load(data)
    window = frame.iloc[offset : offset + limit]
    rows = [
        {str(key): clean_value(value) for key, value in record.items()}
        for record in window.to_dict(orient="records")
    ]
    return {
        "dataset_id": dataset.id,
        "columns": [str(c) for c in frame.columns],
        "rows": rows,
        "total_rows": int(len(frame)),
        "offset": offset,
        "limit": limit,
    }


def delete_dataset(
    db: Session,
    dataset: Dataset,
    *,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
    settings: Settings | None = None,
) -> None:
    settings = settings or get_settings()
    try:
        get_storage(settings).delete(dataset.storage_key)
    except Exception:  # noqa: BLE001 - storage cleanup is best effort
        pass
    audit_service.record(
        db,
        action="datasets.deleted",
        actor_id=actor_id,
        resource_type="dataset",
        resource_id=dataset.id,
        metadata={"slug": dataset.slug},
        request=request,
    )
    db.delete(dataset)
    db.flush()


def read_dataset_bytes(dataset: Dataset, *, settings: Settings | None = None) -> bytes:
    settings = settings or get_settings()
    return get_storage(settings).get(dataset.storage_key)

