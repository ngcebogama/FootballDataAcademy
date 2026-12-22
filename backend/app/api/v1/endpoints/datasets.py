"""Dataset registry endpoints: list, preview, profile, upload, download."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile, status

from app.api.deps import CurrentUser, DbSession, require_permissions
from app.core.config import get_settings
from app.core.errors import PermissionDenied
from app.schemas.common import StatusResponse
from app.schemas.dataset import DatasetOut, DatasetPreview, DatasetProfile, DatasetUpdate
from app.services import audit_service, dataset_service

router = APIRouter(prefix="/datasets", tags=["datasets"])
dataset_guard = [Depends(require_permissions("datasets:write"))]


def _can_read_all(user) -> bool:
    return user.has_permission("datasets:write")


@router.get("", response_model=list[DatasetOut])
def list_datasets(db: DbSession, user: CurrentUser) -> list[DatasetOut]:
    datasets = dataset_service.list_datasets(
        db, user_id=user.id, can_read_all=_can_read_all(user)
    )
    return [DatasetOut.model_validate(dataset) for dataset in datasets]


@router.get("/{dataset_id}", response_model=DatasetOut)
def get_dataset(dataset_id: uuid.UUID, db: DbSession, user: CurrentUser) -> DatasetOut:
    dataset = dataset_service.get_dataset(db, dataset_id)
    dataset_service.assert_can_read(dataset, user_id=user.id, can_read_all=_can_read_all(user))
    return DatasetOut.model_validate(dataset)


@router.get("/{dataset_id}/preview", response_model=DatasetPreview)
def preview_dataset(
    dataset_id: uuid.UUID, db: DbSession, user: CurrentUser, offset: int = 0, limit: int = 25
) -> DatasetPreview:
    dataset = dataset_service.get_dataset(db, dataset_id)
    dataset_service.assert_can_read(dataset, user_id=user.id, can_read_all=_can_read_all(user))
    payload = dataset_service.preview_dataset(db, dataset, offset=offset, limit=limit)
    return DatasetPreview(**payload)


@router.get("/{dataset_id}/profile", response_model=DatasetProfile)
def profile_dataset(dataset_id: uuid.UUID, db: DbSession, user: CurrentUser) -> DatasetProfile:
    dataset = dataset_service.get_dataset(db, dataset_id)
    dataset_service.assert_can_read(dataset, user_id=user.id, can_read_all=_can_read_all(user))
    profile = dataset.profile or {}
    return DatasetProfile(
        dataset_id=dataset.id,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        columns=dataset.columns or [],
        numeric_summary=profile.get("numeric_summary", {}),
        missing_cells=int(profile.get("missing_cells", 0)),
        duplicate_rows=int(profile.get("duplicate_rows", 0)),
    )


@router.get("/{dataset_id}/download")
def download_dataset(dataset_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    dataset = dataset_service.get_dataset(db, dataset_id)
    dataset_service.assert_can_read(dataset, user_id=user.id, can_read_all=_can_read_all(user))
    data = dataset_service.read_dataset_bytes(dataset)
    media_type = "text/csv" if dataset.format == "csv" else "application/json"
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{dataset.file_name}"'},
    )


@router.post(
    "", response_model=DatasetOut, status_code=status.HTTP_201_CREATED, dependencies=dataset_guard
)
def upload_dataset(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
    name: str = Form(...),
    description: str = Form(default=""),
    is_public: bool = Form(default=True),
    tags: str = Form(default=""),
) -> DatasetOut:
    settings = get_settings()
    data = file.file.read(settings.max_upload_bytes + 1)
    dataset = dataset_service.create_dataset(
        db,
        file_name=file.filename or "upload.csv",
        data=data,
        name=name,
        description=description,
        owner_id=user.id,
        is_public=is_public,
        tags=[tag.strip() for tag in tags.split(",") if tag.strip()],
        request=request,
        settings=settings,
    )
    db.commit()
    return DatasetOut.model_validate(dataset)


@router.patch("/{dataset_id}", response_model=DatasetOut, dependencies=dataset_guard)
def update_dataset(
    dataset_id: uuid.UUID, payload: DatasetUpdate, db: DbSession, user: CurrentUser
) -> DatasetOut:
    dataset = dataset_service.get_dataset(db, dataset_id)
    if dataset.owner_id not in (None, user.id) and not user.has_permission("users:manage"):
        raise PermissionDenied("Only the dataset owner or an administrator can edit it.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(dataset, field, value)
    db.flush()
    db.commit()
    return DatasetOut.model_validate(dataset)


@router.delete("/{dataset_id}", response_model=StatusResponse, dependencies=dataset_guard)
def delete_dataset(
    dataset_id: uuid.UUID, request: Request, db: DbSession, user: CurrentUser
) -> StatusResponse:
    dataset = dataset_service.get_dataset(db, dataset_id)
    if dataset.owner_id not in (None, user.id) and not user.has_permission("users:manage"):
        raise PermissionDenied("Only the dataset owner or an administrator can delete it.")
    dataset_service.delete_dataset(db, dataset, actor_id=user.id, request=request)
    audit_service.record(
        db, action="datasets.delete_confirmed", actor_id=user.id, resource_type="dataset",
        resource_id=dataset_id, request=request,
    )
    db.commit()
    return StatusResponse(status="ok", detail="Dataset deleted.")
