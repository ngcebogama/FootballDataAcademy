"""Project studio and portfolio endpoints."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import CurrentUser, DbSession, require_permissions
from app.core.errors import NotFound
from app.schemas.common import StatusResponse
from app.schemas.project import (
    PortfolioItemCreate,
    PortfolioItemOut,
    ProjectOut,
    ReviewRequest,
    SubmissionCreate,
    SubmissionOut,
    SubmissionUpdate,
)
from app.services import project_service

router = APIRouter(tags=["projects"])
review_guard = [Depends(require_permissions("projects:review"))]


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(
    db: DbSession, user: CurrentUser, programme_id: uuid.UUID | None = None
) -> list[ProjectOut]:
    projects = project_service.list_projects(
        db,
        programme_id=programme_id,
        include_unpublished=user.has_permission("curriculum:write"),
    )
    return [ProjectOut.model_validate(project) for project in projects]


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> ProjectOut:
    project = project_service.get_project(
        db, project_id, include_unpublished=user.has_permission("curriculum:write")
    )
    return ProjectOut.model_validate(project)


@router.post(
    "/projects/submissions", response_model=SubmissionOut, status_code=status.HTTP_201_CREATED
)
def create_submission(
    payload: SubmissionCreate, request: Request, db: DbSession, user: CurrentUser
) -> SubmissionOut:
    submission = project_service.create_submission(db, user_id=user.id, data=payload, request=request)
    db.commit()
    return SubmissionOut.model_validate(submission)


@router.get("/projects/submissions", response_model=list[SubmissionOut])
def list_submissions(
    db: DbSession, user: CurrentUser, status_filter: str | None = None, all_learners: bool = False
) -> list[SubmissionOut]:
    reviewer = user.has_permission("projects:review")
    rows = project_service.list_submissions(
        db,
        user_id=None if (all_learners and reviewer) else user.id,
        status=status_filter,
    )
    return [SubmissionOut.model_validate(row) for row in rows]


@router.get("/projects/submissions/{submission_id}", response_model=SubmissionOut)
def get_submission(submission_id: uuid.UUID, db: DbSession, user: CurrentUser) -> SubmissionOut:
    submission = project_service.get_submission(db, submission_id)
    if submission.user_id != user.id and not user.has_permission("projects:review"):
        raise NotFound("Submission not found.")
    return SubmissionOut.model_validate(submission)


@router.patch("/projects/submissions/{submission_id}", response_model=SubmissionOut)
def update_submission(
    submission_id: uuid.UUID,
    payload: SubmissionUpdate,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> SubmissionOut:
    submission = project_service.get_submission(db, submission_id)
    project_service.update_submission(
        db, submission=submission, data=payload, actor_id=user.id, request=request
    )
    db.commit()
    return SubmissionOut.model_validate(submission)


@router.post(
    "/projects/submissions/{submission_id}/review",
    response_model=SubmissionOut,
    dependencies=review_guard,
)
def review_submission(
    submission_id: uuid.UUID,
    payload: ReviewRequest,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> SubmissionOut:
    submission = project_service.get_submission(db, submission_id)
    project_service.review_submission(
        db, reviewer_id=user.id, submission=submission, data=payload, request=request
    )
    db.commit()
    return SubmissionOut.model_validate(submission)


@router.get("/portfolio", response_model=list[PortfolioItemOut])
def list_portfolio(db: DbSession, user: CurrentUser) -> list[PortfolioItemOut]:
    return [
        PortfolioItemOut.model_validate(item)
        for item in project_service.list_portfolio(db, user.id)
    ]


@router.post("/portfolio", response_model=PortfolioItemOut, status_code=status.HTTP_201_CREATED)
def create_portfolio_item(
    payload: PortfolioItemCreate, db: DbSession, user: CurrentUser
) -> PortfolioItemOut:
    item = project_service.create_portfolio_item(db, user_id=user.id, data=payload)
    db.commit()
    return PortfolioItemOut.model_validate(item)


@router.delete("/portfolio/{item_id}", response_model=StatusResponse)
def delete_portfolio_item(item_id: uuid.UUID, db: DbSession, user: CurrentUser) -> StatusResponse:
    project_service.delete_portfolio_item(db, user_id=user.id, item_id=item_id)
    db.commit()
    return StatusResponse(status="ok", detail="Portfolio item removed.")
