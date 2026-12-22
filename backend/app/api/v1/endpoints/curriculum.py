"""Curriculum endpoints: browse (all roles) and author (instructor/admin)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import CurrentUser, DbSession, require_permissions
from app.schemas.curriculum import (
    CompetencyOut,
    CurriculumImportRequest,
    LessonBlocksReplace,
    LessonCreate,
    LessonDetail,
    LessonSummary,
    LessonUpdate,
    ModuleCreate,
    ModuleSummary,
    ModuleUpdate,
    ProgrammeCreate,
    ProgrammeDetail,
    ProgrammeSummary,
    ProgrammeUpdate,
)
from app.services import curriculum_service

router = APIRouter(prefix="/curriculum", tags=["curriculum"])
write_guard = [Depends(require_permissions("curriculum:write"))]


@router.get("/programmes", response_model=list[ProgrammeSummary])
def list_programmes(db: DbSession, user: CurrentUser) -> list[ProgrammeSummary]:
    programmes = curriculum_service.list_programmes(
        db, include_unpublished=user.has_permission("curriculum:write")
    )
    return [curriculum_service.programme_summary(p) for p in programmes]


@router.get("/competencies", response_model=list[CompetencyOut])
def list_competencies(db: DbSession, user: CurrentUser) -> list[CompetencyOut]:
    return [
        CompetencyOut.model_validate(competency)
        for competency in curriculum_service.list_competencies(db)
    ]


@router.get("/programmes/{slug}", response_model=ProgrammeDetail)
def get_programme(slug: str, db: DbSession, user: CurrentUser) -> ProgrammeDetail:
    programme = curriculum_service.get_programme(
        db, slug=slug, include_unpublished=user.has_permission("curriculum:write")
    )
    return curriculum_service.programme_detail(programme)


@router.get("/lessons/{lesson_id}", response_model=LessonDetail)
def get_lesson(lesson_id: uuid.UUID, db: DbSession, user: CurrentUser) -> LessonDetail:
    lesson = curriculum_service.get_lesson(
        db, lesson_id, include_unpublished=user.has_permission("curriculum:write")
    )
    return curriculum_service.lesson_detail(lesson)


@router.post(
    "/programmes",
    response_model=ProgrammeDetail,
    status_code=status.HTTP_201_CREATED,
    dependencies=write_guard,
)
def create_programme(
    payload: ProgrammeCreate, request: Request, db: DbSession, user: CurrentUser
) -> ProgrammeDetail:
    programme = curriculum_service.create_programme(db, payload, actor_id=user.id, request=request)
    db.commit()
    return curriculum_service.programme_detail(programme)


@router.patch(
    "/programmes/{programme_id}", response_model=ProgrammeDetail, dependencies=write_guard
)
def update_programme(
    programme_id: uuid.UUID,
    payload: ProgrammeUpdate,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> ProgrammeDetail:
    programme = curriculum_service.get_programme(
        db, programme_id=programme_id, include_unpublished=True
    )
    curriculum_service.update_programme(db, programme, payload, actor_id=user.id, request=request)
    db.commit()
    return curriculum_service.programme_detail(programme)


@router.post(
    "/programmes/{programme_id}/modules",
    response_model=ModuleSummary,
    status_code=status.HTTP_201_CREATED,
    dependencies=write_guard,
)
def create_module(
    programme_id: uuid.UUID,
    payload: ModuleCreate,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> ModuleSummary:
    programme = curriculum_service.get_programme(
        db, programme_id=programme_id, include_unpublished=True
    )
    module = curriculum_service.create_module(
        db, programme, payload, actor_id=user.id, request=request
    )
    db.commit()
    return curriculum_service.module_summary(module)


@router.patch("/modules/{module_id}", response_model=ModuleSummary, dependencies=write_guard)
def update_module(
    module_id: uuid.UUID,
    payload: ModuleUpdate,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> ModuleSummary:
    module = curriculum_service.get_module(db, module_id, include_unpublished=True)
    curriculum_service.update_module(db, module, payload, actor_id=user.id, request=request)
    db.commit()
    return curriculum_service.module_summary(module)


@router.post(
    "/modules/{module_id}/lessons",
    response_model=LessonSummary,
    status_code=status.HTTP_201_CREATED,
    dependencies=write_guard,
)
def create_lesson(
    module_id: uuid.UUID,
    payload: LessonCreate,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> LessonSummary:
    module = curriculum_service.get_module(db, module_id, include_unpublished=True)
    lesson = curriculum_service.create_lesson(db, module, payload, actor_id=user.id, request=request)
    db.commit()
    return curriculum_service.lesson_summary(lesson)


@router.patch("/lessons/{lesson_id}", response_model=LessonDetail, dependencies=write_guard)
def update_lesson(
    lesson_id: uuid.UUID,
    payload: LessonUpdate,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> LessonDetail:
    lesson = curriculum_service.get_lesson(db, lesson_id, include_unpublished=True)
    curriculum_service.update_lesson(db, lesson, payload, actor_id=user.id, request=request)
    db.commit()
    return curriculum_service.lesson_detail(lesson)


@router.put("/lessons/{lesson_id}/blocks", response_model=LessonDetail, dependencies=write_guard)
def replace_blocks(
    lesson_id: uuid.UUID,
    payload: LessonBlocksReplace,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> LessonDetail:
    lesson = curriculum_service.get_lesson(db, lesson_id, include_unpublished=True)
    curriculum_service.replace_blocks(db, lesson, payload.blocks, actor_id=user.id, request=request)
    db.commit()
    db.refresh(lesson)
    return curriculum_service.lesson_detail(lesson)


@router.post("/import", dependencies=write_guard)
def import_curriculum(
    payload: CurriculumImportRequest, request: Request, db: DbSession, user: CurrentUser
) -> dict:
    result = curriculum_service.import_outline(
        db,
        payload.payload,
        replace_existing=payload.replace_existing,
        actor_id=user.id,
        request=request,
    )
    db.commit()
    return result


@router.get("/export/{slug}", dependencies=write_guard)
def export_curriculum(slug: str, db: DbSession) -> dict:
    programme = curriculum_service.get_programme(db, slug=slug, include_unpublished=True)
    return curriculum_service.export_programme(db, programme)

