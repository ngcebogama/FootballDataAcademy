"""Curriculum contracts (programmes, modules, lessons, blocks, competencies)."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel

BlockKind = Literal[
    "objective",
    "concept",
    "football_application",
    "code_example",
    "exercise",
    "deliverable",
    "callout",
    "note",
]


class CompetencyOut(ORMModel):
    id: uuid.UUID
    code: str
    name: str
    description: str
    domain: str


class BlockOut(ORMModel):
    id: uuid.UUID
    kind: str
    title: str
    body: str
    code: str | None = None
    position: int
    meta: dict[str, Any] = Field(default_factory=dict)


class BlockIn(BaseModel):
    kind: BlockKind
    title: str = Field(default="", max_length=200)
    body: str = ""
    code: str | None = None
    position: int = 0
    meta: dict[str, Any] = Field(default_factory=dict)


class LessonSummary(ORMModel):
    id: uuid.UUID
    module_id: uuid.UUID
    slug: str
    title: str
    topic: str
    objective: str
    estimated_minutes: int
    position: int
    is_published: bool
    competencies: list[CompetencyOut] = Field(default_factory=list)


class LessonDetail(LessonSummary):
    blocks: list[BlockOut] = Field(default_factory=list)
    module_slug: str = ""
    module_title: str = ""
    programme_slug: str = ""
    programme_title: str = ""


class ModuleSummary(ORMModel):
    id: uuid.UUID
    programme_id: uuid.UUID
    slug: str
    title: str
    description: str
    position: int
    is_published: bool
    lessons: list[LessonSummary] = Field(default_factory=list)


class ProgrammeSummary(ORMModel):
    id: uuid.UUID
    slug: str
    title: str
    tagline: str
    description: str
    level: str
    duration_weeks: int
    version: int
    is_published: bool
    module_count: int = 0
    lesson_count: int = 0


class ProgrammeDetail(ProgrammeSummary):
    modules: list[ModuleSummary] = Field(default_factory=list)


# --- authoring ----------------------------------------------------------
class ProgrammeCreate(BaseModel):
    slug: str = Field(max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(max_length=200)
    tagline: str = Field(default="", max_length=255)
    description: str = ""
    level: str = Field(default="beginner", max_length=48)
    duration_weeks: int = Field(default=4, ge=1, le=104)
    is_published: bool = True


class ProgrammeUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    tagline: str | None = Field(default=None, max_length=255)
    description: str | None = None
    level: str | None = Field(default=None, max_length=48)
    duration_weeks: int | None = Field(default=None, ge=1, le=104)
    is_published: bool | None = None


class ModuleCreate(BaseModel):
    slug: str = Field(max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(max_length=200)
    description: str = ""
    position: int | None = None
    is_published: bool = True


class ModuleUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    description: str | None = None
    position: int | None = None
    is_published: bool | None = None


class LessonCreate(BaseModel):
    slug: str = Field(max_length=140, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(max_length=200)
    topic: str = Field(default="", max_length=255)
    objective: str = ""
    estimated_minutes: int = Field(default=30, ge=5, le=600)
    position: int | None = None
    is_published: bool = True
    competency_codes: list[str] = Field(default_factory=list)


class LessonUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    topic: str | None = Field(default=None, max_length=255)
    objective: str | None = None
    estimated_minutes: int | None = Field(default=None, ge=5, le=600)
    position: int | None = None
    is_published: bool | None = None
    competency_codes: list[str] | None = None


class LessonBlocksReplace(BaseModel):
    blocks: list[BlockIn]


class CurriculumImportRequest(BaseModel):
    """Plug-and-play curriculum import.

    Accepts the same JSON shape that `GET /curriculum/export` produces, or the
    legacy extraction shape (`{programme, modules[], questions[], projects[]}`).
    """

    payload: dict[str, Any]
    replace_existing: bool = False
