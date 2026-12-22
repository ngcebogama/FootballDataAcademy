"""Projects, submissions, instructor review and learner portfolio."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import InvalidState, NotFound, PermissionDenied
from app.core.security import utcnow
from app.models.curriculum import Programme
from app.models.project import PortfolioItem, Project, ProjectSubmission
from app.schemas.project import (
    PortfolioItemCreate,
    ReviewRequest,
    SubmissionCreate,
    SubmissionUpdate,
)
from app.services import audit_service, learning_service


def list_projects(
    db: Session, *, programme_id: uuid.UUID | None = None, include_unpublished: bool = False
) -> list[Project]:
    stmt = select(Project).order_by(Project.position, Project.title)
    if programme_id:
        stmt = stmt.where(Project.programme_id == programme_id)
    if not include_unpublished:
        stmt = stmt.where(Project.is_published.is_(True))
    return list(db.scalars(stmt))


def get_project(db: Session, project_id: uuid.UUID, *, include_unpublished: bool = False) -> Project:
    project = db.get(Project, project_id)
    if project is None or (not include_unpublished and not project.is_published):
        raise NotFound("Project not found.")
    return project


def list_submissions(
    db: Session,
    *,
    user_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = 100,
) -> list[ProjectSubmission]:
    stmt = select(ProjectSubmission).order_by(ProjectSubmission.updated_at.desc()).limit(limit)
    if user_id is not None:
        stmt = stmt.where(ProjectSubmission.user_id == user_id)
    if status:
        stmt = stmt.where(ProjectSubmission.status == status)
    return list(db.scalars(stmt))


def get_submission(db: Session, submission_id: uuid.UUID) -> ProjectSubmission:
    submission = db.get(ProjectSubmission, submission_id)
    if submission is None:
        raise NotFound("Submission not found.")
    return submission


def create_submission(
    db: Session, *, user_id: uuid.UUID, data: SubmissionCreate, request: Any = None
) -> ProjectSubmission:
    project = get_project(db, data.project_id)
    programme = db.get(Programme, project.programme_id)
    enrollment = None
    if programme is not None:
        enrollment, _ = learning_service.enroll(
            db, user_id=user_id, programme=programme, request=request
        )
    now = utcnow()
    submission = ProjectSubmission(
        project_id=project.id,
        user_id=user_id,
        enrollment_id=enrollment.id if enrollment else None,
        dataset_id=data.dataset_id,
        title=data.title[:200],
        content=data.content,
        status="submitted" if data.submit else "draft",
        submitted_at=now if data.submit else None,
    )
    db.add(submission)
    db.flush()
    audit_service.record(
        db,
        action="projects.submission.created",
        actor_id=user_id,
        resource_type="project_submission",
        resource_id=submission.id,
        metadata={"project": project.slug, "submitted": data.submit},
        request=request,
    )
    return submission


def update_submission(
    db: Session,
    *,
    submission: ProjectSubmission,
    data: SubmissionUpdate,
    actor_id: uuid.UUID,
    request: Any = None,
) -> ProjectSubmission:
    if submission.user_id != actor_id:
        raise PermissionDenied("You can only edit your own submissions.")
    if submission.status not in ("draft", "changes_requested", "submitted"):
        raise InvalidState("A graded submission cannot be edited.")
    changes = data.model_dump(exclude_unset=True)
    submit = bool(changes.pop("submit", False))
    for field, value in changes.items():
        if value is not None:
            setattr(submission, field, value[:200] if field == "title" else value)
    if submit and submission.status in ("draft", "changes_requested"):
        submission.status = "submitted"
        submission.submitted_at = utcnow()
    db.flush()
    audit_service.record(
        db,
        action="projects.submission.updated",
        actor_id=actor_id,
        resource_type="project_submission",
        resource_id=submission.id,
        metadata={"submitted": submit, "status": submission.status},
        request=request,
    )
    return submission


def review_submission(
    db: Session,
    *,
    reviewer_id: uuid.UUID,
    submission: ProjectSubmission,
    data: ReviewRequest,
    request: Any = None,
) -> ProjectSubmission:
    if submission.status == "draft":
        raise InvalidState("Draft submissions cannot be reviewed.")
    submission.status = data.status
    submission.score = float(data.score)
    submission.max_score = float(data.max_score)
    submission.feedback = data.feedback
    submission.reviewed_by_id = reviewer_id
    submission.reviewed_at = utcnow()
    db.flush()
    audit_service.record(
        db,
        action="projects.submission.reviewed",
        actor_id=reviewer_id,
        resource_type="project_submission",
        resource_id=submission.id,
        metadata={"status": data.status, "score": data.score, "max_score": data.max_score},
        request=request,
    )
    return submission


def list_portfolio(db: Session, user_id: uuid.UUID) -> list[PortfolioItem]:
    return list(
        db.scalars(
            select(PortfolioItem)
            .where(PortfolioItem.user_id == user_id)
            .order_by(PortfolioItem.created_at.desc())
        )
    )


def create_portfolio_item(
    db: Session, *, user_id: uuid.UUID, data: PortfolioItemCreate
) -> PortfolioItem:
    item = PortfolioItem(
        user_id=user_id,
        title=data.title[:200],
        summary=data.summary,
        kind=data.kind,
        ref_type=data.ref_type,
        ref_id=data.ref_id,
        is_public=data.is_public,
    )
    db.add(item)
    db.flush()
    return item


def delete_portfolio_item(db: Session, *, user_id: uuid.UUID, item_id: uuid.UUID) -> None:
    item = db.get(PortfolioItem, item_id)
    if item is None:
        raise NotFound("Portfolio item not found.")
    if item.user_id != user_id:
        raise PermissionDenied("You can only remove your own portfolio items.")
    db.delete(item)
    db.flush()

