"""Curriculum authoring, plug-and-play import/export and lookups."""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.models.assessment import Quiz, QuizQuestion
from app.models.curriculum import Competency, Lesson, LessonBlock, Module, Programme
from app.models.project import Project
from app.schemas.curriculum import (
    BlockIn,
    BlockOut,
    CompetencyOut,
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
from app.services import audit_service

SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    return SLUG_RE.sub("-", value.lower()).strip("-")[:120] or "item"


def _audit(
    db: Session,
    action: str,
    *,
    actor_id: uuid.UUID | None = None,
    resource_type: str = "",
    resource_id: str | uuid.UUID = "",
    metadata: dict[str, Any] | None = None,
    request: Any = None,
) -> None:
    audit_service.record(
        db,
        action=action,
        actor_id=actor_id,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata=metadata,
        request=request,
    )


def list_programmes(db: Session, *, include_unpublished: bool = False) -> list[Programme]:
    stmt = select(Programme).order_by(Programme.position, Programme.title)
    if not include_unpublished:
        stmt = stmt.where(Programme.is_published.is_(True))
    return list(db.scalars(stmt))


def get_programme(
    db: Session,
    *,
    programme_id: uuid.UUID | None = None,
    slug: str | None = None,
    include_unpublished: bool = False,
) -> Programme:
    stmt = select(Programme)
    if programme_id:
        stmt = stmt.where(Programme.id == programme_id)
    elif slug:
        stmt = stmt.where(Programme.slug == slug)
    else:
        raise NotFound("Programme not specified.")
    programme = db.scalar(stmt)
    if programme is None or (not include_unpublished and not programme.is_published):
        raise NotFound("Programme not found.")
    return programme


def get_lesson(db: Session, lesson_id: uuid.UUID, *, include_unpublished: bool = False) -> Lesson:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None or (not include_unpublished and not lesson.is_published):
        raise NotFound("Lesson not found.")
    return lesson


def get_module(db: Session, module_id: uuid.UUID, *, include_unpublished: bool = False) -> Module:
    module = db.get(Module, module_id)
    if module is None or (not include_unpublished and not module.is_published):
        raise NotFound("Module not found.")
    return module


def count_lessons(programme: Programme) -> int:
    return sum(len(module.lessons) for module in programme.modules)


def list_competencies(db: Session) -> list[Competency]:
    return list(db.scalars(select(Competency).order_by(Competency.domain, Competency.code)))


def create_programme(
    db: Session, data: ProgrammeCreate, *, actor_id: uuid.UUID | None = None, request: Any = None
) -> Programme:
    if db.scalar(select(Programme).where(Programme.slug == data.slug)):
        raise Conflict(f"A programme with slug '{data.slug}' already exists.")
    programme = Programme(**data.model_dump())
    db.add(programme)
    db.flush()
    _audit(
        db,
        "curriculum.programme.created",
        actor_id=actor_id,
        resource_type="programme",
        resource_id=programme.id,
        metadata={"slug": programme.slug},
        request=request,
    )
    return programme


def update_programme(
    db: Session,
    programme: Programme,
    data: ProgrammeUpdate,
    *,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> Programme:
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(programme, field, value)
    db.flush()
    _audit(
        db,
        "curriculum.programme.updated",
        actor_id=actor_id,
        resource_type="programme",
        resource_id=programme.id,
        metadata=changes,
        request=request,
    )
    return programme


def create_module(
    db: Session,
    programme: Programme,
    data: ModuleCreate,
    *,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> Module:
    exists = db.scalar(
        select(Module).where(Module.programme_id == programme.id, Module.slug == data.slug)
    )
    if exists:
        raise Conflict(f"Module slug '{data.slug}' already exists in this programme.")
    position = data.position
    if position is None:
        position = (
            db.scalar(select(func.max(Module.position)).where(Module.programme_id == programme.id))
            or 0
        ) + 1
    module = Module(
        programme_id=programme.id,
        slug=data.slug,
        title=data.title,
        description=data.description,
        position=position,
        is_published=data.is_published,
    )
    db.add(module)
    db.flush()
    _audit(
        db,
        "curriculum.module.created",
        actor_id=actor_id,
        resource_type="module",
        resource_id=module.id,
        metadata={"programme": programme.slug, "slug": module.slug},
        request=request,
    )
    return module


def update_module(
    db: Session,
    module: Module,
    data: ModuleUpdate,
    *,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> Module:
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(module, field, value)
    db.flush()
    _audit(
        db,
        "curriculum.module.updated",
        actor_id=actor_id,
        resource_type="module",
        resource_id=module.id,
        metadata=changes,
        request=request,
    )
    return module


def resolve_competencies(db: Session, codes: list[str]) -> list[Competency]:
    """Fetch competencies by code, creating placeholders for unknown codes."""
    resolved: list[Competency] = []
    for raw in codes:
        code = raw.strip().upper()
        if not code:
            continue
        competency = db.scalar(select(Competency).where(Competency.code == code))
        if competency is None:
            competency = Competency(
                code=code,
                name=code.replace("_", " ").replace(".", " — ").title(),
                description="",
                domain="general",
            )
            db.add(competency)
            db.flush()
        resolved.append(competency)
    return resolved


def create_lesson(
    db: Session,
    module: Module,
    data: LessonCreate,
    *,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> Lesson:
    exists = db.scalar(
        select(Lesson).where(Lesson.module_id == module.id, Lesson.slug == data.slug)
    )
    if exists:
        raise Conflict(f"Lesson slug '{data.slug}' already exists in this module.")
    position = data.position
    if position is None:
        position = (
            db.scalar(select(func.max(Lesson.position)).where(Lesson.module_id == module.id)) or 0
        ) + 1
    lesson = Lesson(
        module_id=module.id,
        slug=data.slug,
        title=data.title,
        topic=data.topic,
        objective=data.objective,
        estimated_minutes=data.estimated_minutes,
        position=position,
        is_published=data.is_published,
        competencies=resolve_competencies(db, data.competency_codes),
    )
    db.add(lesson)
    db.flush()
    _audit(
        db,
        "curriculum.lesson.created",
        actor_id=actor_id,
        resource_type="lesson",
        resource_id=lesson.id,
        metadata={"module": module.slug, "slug": lesson.slug},
        request=request,
    )
    return lesson


def update_lesson(
    db: Session,
    lesson: Lesson,
    data: LessonUpdate,
    *,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> Lesson:
    changes = data.model_dump(exclude_unset=True)
    competency_codes = changes.pop("competency_codes", None)
    for field, value in changes.items():
        setattr(lesson, field, value)
    if competency_codes is not None:
        lesson.competencies = resolve_competencies(db, competency_codes)
    db.flush()
    _audit(
        db,
        "curriculum.lesson.updated",
        actor_id=actor_id,
        resource_type="lesson",
        resource_id=lesson.id,
        metadata={k: v for k, v in changes.items()},
        request=request,
    )
    return lesson


def replace_blocks(
    db: Session,
    lesson: Lesson,
    blocks: list[BlockIn],
    *,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> Lesson:
    lesson.blocks.clear()
    db.flush()
    for index, block in enumerate(blocks):
        lesson.blocks.append(
            LessonBlock(
                kind=block.kind,
                title=block.title,
                body=block.body,
                code=block.code,
                position=block.position if block.position else index,
                meta=block.meta or {},
            )
        )
    db.flush()
    _audit(
        db,
        "curriculum.lesson.blocks_replaced",
        actor_id=actor_id,
        resource_type="lesson",
        resource_id=lesson.id,
        metadata={"block_count": len(blocks)},
        request=request,
    )
    return lesson


# --- plug-and-play outline import / export --------------------------------
def export_programme(db: Session, programme: Programme) -> dict[str, Any]:
    """Serialise a programme into the canonical outline document."""
    lesson_slugs: dict[uuid.UUID, str] = {}
    modules_out: list[dict[str, Any]] = []
    for module in sorted(programme.modules, key=lambda m: (m.position, m.title)):
        lessons_out = []
        for lesson in sorted(module.lessons, key=lambda item: (item.position, item.title)):
            lesson_slugs[lesson.id] = lesson.slug
            lessons_out.append(
                {
                    "slug": lesson.slug,
                    "title": lesson.title,
                    "topic": lesson.topic,
                    "objective": lesson.objective,
                    "estimated_minutes": lesson.estimated_minutes,
                    "position": lesson.position,
                    "is_published": lesson.is_published,
                    "competency_codes": [c.code for c in lesson.competencies],
                    "blocks": [
                        {
                            "kind": b.kind,
                            "title": b.title,
                            "body": b.body,
                            "code": b.code,
                            "position": b.position,
                            "meta": b.meta or {},
                        }
                        for b in sorted(lesson.blocks, key=lambda x: x.position)
                    ],
                }
            )
        modules_out.append(
            {
                "slug": module.slug,
                "title": module.title,
                "description": module.description,
                "position": module.position,
                "is_published": module.is_published,
                "lessons": lessons_out,
            }
        )

    quizzes = db.scalars(select(Quiz).where(Quiz.programme_id == programme.id)).all()
    competency_codes = {c.id: c.code for c in db.scalars(select(Competency))}
    quizzes_out = [
        {
            "slug": quiz.slug,
            "title": quiz.title,
            "description": quiz.description,
            "kind": quiz.kind,
            "passing_percentage": quiz.passing_percentage,
            "max_attempts": quiz.max_attempts,
            "lesson_slug": lesson_slugs.get(quiz.lesson_id) if quiz.lesson_id else None,
            "questions": [
                {
                    "kind": q.kind,
                    "prompt": q.prompt,
                    "options": q.options,
                    "correct_index": q.correct_index,
                    "expected_answer": q.expected_answer,
                    "explanation": q.explanation,
                    "points": q.points,
                    "position": q.position,
                    "competency_code": competency_codes.get(q.competency_id),
                }
                for q in sorted(quiz.questions, key=lambda x: x.position)
            ],
        }
        for quiz in sorted(quizzes, key=lambda q: (q.position, q.title))
    ]

    projects = db.scalars(select(Project).where(Project.programme_id == programme.id)).all()
    projects_out = [
        {
            "slug": p.slug,
            "title": p.title,
            "description": p.description,
            "brief": p.brief,
            "checklist": p.checklist,
            "position": p.position,
            "required_for_completion": p.required_for_completion,
            "is_published": p.is_published,
        }
        for p in sorted(projects, key=lambda x: (x.position, x.title))
    ]

    return {
        "programme": {
            "slug": programme.slug,
            "title": programme.title,
            "tagline": programme.tagline,
            "description": programme.description,
            "level": programme.level,
            "duration_weeks": programme.duration_weeks,
            "is_published": programme.is_published,
            "version": programme.version,
        },
        "modules": modules_out,
        "quizzes": quizzes_out,
        "projects": projects_out,
    }


def import_outline(
    db: Session,
    payload: dict[str, Any],
    *,
    replace_existing: bool = False,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> dict[str, Any]:
    """Upsert a canonical outline document. Idempotent: re-importing is safe."""
    programme_data = payload.get("programme")
    if not isinstance(programme_data, dict) or not programme_data.get("slug"):
        raise BadRequest("Outline document must contain a 'programme' object with a 'slug'.")

    slug = slugify(str(programme_data["slug"]))
    programme = db.scalar(select(Programme).where(Programme.slug == slug))
    if programme is None:
        programme = Programme(
            slug=slug,
            title=str(programme_data.get("title") or slug)[:200],
            version=1,
            position=0,
        )
        db.add(programme)
        db.flush()
    else:
        programme.version += 1
    for field in ("title", "tagline", "description", "level", "duration_weeks", "is_published"):
        if programme_data.get(field) is not None:
            setattr(programme, field, programme_data[field])

    for comp in payload.get("competencies") or []:
        code = str(comp.get("code", "")).strip().upper()
        if not code:
            continue
        existing = db.scalar(select(Competency).where(Competency.code == code))
        if existing is None:
            db.add(
                Competency(
                    code=code,
                    name=str(comp.get("name") or code)[:160],
                    description=str(comp.get("description") or ""),
                    domain=str(comp.get("domain") or "general")[:48],
                )
            )
        else:
            existing.name = str(comp.get("name") or existing.name)[:160]
            existing.description = str(comp.get("description") or existing.description)
            existing.domain = str(comp.get("domain") or existing.domain)[:48]
    db.flush()

    lesson_lookup: dict[str, Lesson] = {}
    seen_modules: set[str] = set()
    for m_index, mdata in enumerate(payload.get("modules") or [], start=1):
        m_slug = slugify(str(mdata.get("slug") or mdata.get("title") or f"module-{m_index}"))
        seen_modules.add(m_slug)
        module = db.scalar(
            select(Module).where(Module.programme_id == programme.id, Module.slug == m_slug)
        )
        if module is None:
            module = Module(programme_id=programme.id, slug=m_slug, title=m_slug)
            db.add(module)
            db.flush()
        module.title = str(mdata.get("title") or module.title)[:200]
        module.description = str(mdata.get("description") or "")
        module.position = int(mdata.get("position") or m_index)
        module.is_published = bool(mdata.get("is_published", True))

        seen_lessons: set[str] = set()
        for l_index, ldata in enumerate(mdata.get("lessons") or [], start=1):
            l_slug = slugify(str(ldata.get("slug") or ldata.get("title") or f"lesson-{l_index}"))
            seen_lessons.add(l_slug)
            lesson = db.scalar(
                select(Lesson).where(Lesson.module_id == module.id, Lesson.slug == l_slug)
            )
            if lesson is None:
                lesson = Lesson(module_id=module.id, slug=l_slug, title=l_slug)
                db.add(lesson)
                db.flush()
            lesson.title = str(ldata.get("title") or lesson.title)[:200]
            lesson.topic = str(ldata.get("topic") or "")[:255]
            lesson.objective = str(ldata.get("objective") or "")
            lesson.estimated_minutes = int(ldata.get("estimated_minutes") or 30)
            lesson.position = int(ldata.get("position") or l_index)
            lesson.is_published = bool(ldata.get("is_published", True))
            lesson.competencies = resolve_competencies(db, ldata.get("competency_codes") or [])

            blocks = ldata.get("blocks")
            if blocks is not None and (replace_existing or not lesson.blocks):
                lesson.blocks.clear()
                db.flush()
                for b_index, bdata in enumerate(blocks):
                    lesson.blocks.append(
                        LessonBlock(
                            kind=str(bdata.get("kind") or "concept")[:32],
                            title=str(bdata.get("title") or "")[:200],
                            body=str(bdata.get("body") or ""),
                            code=bdata.get("code"),
                            position=int(bdata.get("position", b_index)),
                            meta=bdata.get("meta") or {},
                        )
                    )
                db.flush()
            lesson_lookup.setdefault(l_slug, lesson)
        if replace_existing:
            for extra in list(module.lessons):
                if extra.slug not in seen_lessons:
                    db.delete(extra)
    if replace_existing:
        for extra_module in list(programme.modules):
            if extra_module.slug not in seen_modules:
                db.delete(extra_module)
    db.flush()

    quiz_count = 0
    for q_index, qdata in enumerate(payload.get("quizzes") or [], start=1):
        q_slug = slugify(str(qdata.get("slug") or qdata.get("title") or f"quiz-{q_index}"))
        quiz = db.scalar(select(Quiz).where(Quiz.slug == q_slug))
        if quiz is None:
            quiz = Quiz(slug=q_slug, title=q_slug, programme_id=programme.id)
            db.add(quiz)
            db.flush()
        quiz.title = str(qdata.get("title") or quiz.title)[:200]
        quiz.description = str(qdata.get("description") or "")
        quiz.kind = str(qdata.get("kind") or "knowledge_check")[:32]
        quiz.passing_percentage = int(qdata.get("passing_percentage") or 60)
        quiz.max_attempts = int(qdata.get("max_attempts") or 3)
        quiz.programme_id = programme.id
        quiz.position = int(qdata.get("position") or q_index)
        quiz.is_published = bool(qdata.get("is_published", True))
        lesson_slug = qdata.get("lesson_slug")
        quiz.lesson_id = lesson_lookup[lesson_slug].id if lesson_slug in lesson_lookup else None
        questions = qdata.get("questions")
        if questions and (replace_existing or not quiz.questions):
            quiz.questions.clear()
            db.flush()
            for qi, qq in enumerate(questions):
                competency_code = qq.get("competency_code")
                competency_id = None
                if competency_code:
                    competency_id = resolve_competencies(db, [str(competency_code)])[0].id
                quiz.questions.append(
                    QuizQuestion(
                        kind=str(qq.get("kind") or "multiple_choice")[:24],
                        prompt=str(qq["prompt"]),
                        options=list(qq.get("options") or []),
                        correct_index=qq.get("correct_index"),
                        expected_answer=qq.get("expected_answer"),
                        explanation=str(qq.get("explanation") or ""),
                        points=float(qq.get("points") or 1),
                        position=int(qq.get("position", qi)),
                        competency_id=competency_id,
                    )
                )
            db.flush()
        quiz_count += 1

    project_count = 0
    for p_index, pdata in enumerate(payload.get("projects") or [], start=1):
        p_slug = slugify(str(pdata.get("slug") or pdata.get("title") or f"project-{p_index}"))
        project = db.scalar(select(Project).where(Project.slug == p_slug))
        if project is None:
            project = Project(slug=p_slug, programme_id=programme.id, title=p_slug)
            db.add(project)
        project.title = str(pdata.get("title") or project.title)[:200]
        project.description = str(pdata.get("description") or "")
        project.brief = str(pdata.get("brief") or "")
        project.checklist = list(pdata.get("checklist") or [])
        project.position = int(pdata.get("position") or p_index)
        project.is_published = bool(pdata.get("is_published", True))
        project.required_for_completion = bool(pdata.get("required_for_completion", False))
        project_count += 1
    db.flush()

    _audit(
        db,
        "curriculum.outline.imported",
        actor_id=actor_id,
        resource_type="programme",
        resource_id=programme.id,
        metadata={
            "slug": programme.slug,
            "version": programme.version,
            "replace_existing": replace_existing,
            "quizzes": quiz_count,
            "projects": project_count,
        },
        request=request,
    )
    return {
        "programme_id": str(programme.id),
        "programme_slug": programme.slug,
        "version": programme.version,
        "modules": len(programme.modules),
        "lessons": count_lessons(programme),
        "quizzes": quiz_count,
        "projects": project_count,
    }


# --- response builders ----------------------------------------------------
def lesson_summary(lesson: Lesson) -> LessonSummary:
    return LessonSummary(
        id=lesson.id,
        module_id=lesson.module_id,
        slug=lesson.slug,
        title=lesson.title,
        topic=lesson.topic,
        objective=lesson.objective,
        estimated_minutes=lesson.estimated_minutes,
        position=lesson.position,
        is_published=lesson.is_published,
        competencies=[CompetencyOut.model_validate(c) for c in lesson.competencies],
    )


def lesson_detail(lesson: Lesson) -> LessonDetail:
    module = lesson.module
    programme = module.programme if module else None
    return LessonDetail(
        **lesson_summary(lesson).model_dump(),
        blocks=[BlockOut.model_validate(b) for b in sorted(lesson.blocks, key=lambda b: b.position)],
        module_slug=module.slug if module else "",
        module_title=module.title if module else "",
        programme_slug=programme.slug if programme else "",
        programme_title=programme.title if programme else "",
    )


def module_summary(module: Module) -> ModuleSummary:
    return ModuleSummary(
        id=module.id,
        programme_id=module.programme_id,
        slug=module.slug,
        title=module.title,
        description=module.description,
        position=module.position,
        is_published=module.is_published,
        lessons=[
            lesson_summary(lesson)
            for lesson in sorted(module.lessons, key=lambda item: (item.position, item.title))
        ],
    )


def programme_summary(programme: Programme) -> ProgrammeSummary:
    return ProgrammeSummary(
        id=programme.id,
        slug=programme.slug,
        title=programme.title,
        tagline=programme.tagline,
        description=programme.description,
        level=programme.level,
        duration_weeks=programme.duration_weeks,
        version=programme.version,
        is_published=programme.is_published,
        module_count=len(programme.modules),
        lesson_count=count_lessons(programme),
    )


def programme_detail(programme: Programme) -> ProgrammeDetail:
    return ProgrammeDetail(
        **programme_summary(programme).model_dump(),
        modules=[
            module_summary(module)
            for module in sorted(programme.modules, key=lambda m: (m.position, m.title))
        ],
    )





