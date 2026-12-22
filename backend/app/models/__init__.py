"""SQLAlchemy models. Importing this package registers every table on Base.metadata."""
from app.models.ai import AiUsageEvent, Conversation, Message, ReferenceChunk
from app.models.assessment import (
    LearnerCompetency,
    Quiz,
    QuizAttempt,
    QuizAttemptAnswer,
    QuizQuestion,
    Rubric,
    RubricCriterion,
    competency_level,
)
from app.models.audit import AuditLog
from app.models.curriculum import (
    Competency,
    Lesson,
    LessonBlock,
    Module,
    Programme,
    lesson_competencies,
)
from app.models.dataset import Dataset
from app.models.identity import (
    Permission,
    RefreshToken,
    Role,
    User,
    role_permissions,
    user_roles,
)
from app.models.lab import CodeRun
from app.models.learning import Enrollment, LearnerNote, LessonProgress
from app.models.project import PortfolioItem, Project, ProjectSubmission

__all__ = [
    "AiUsageEvent",
    "AuditLog",
    "CodeRun",
    "Competency",
    "Conversation",
    "Dataset",
    "Enrollment",
    "LearnerCompetency",
    "LearnerNote",
    "Lesson",
    "LessonBlock",
    "LessonProgress",
    "Message",
    "Module",
    "Permission",
    "PortfolioItem",
    "Programme",
    "Project",
    "ProjectSubmission",
    "Quiz",
    "QuizAttempt",
    "QuizAttemptAnswer",
    "QuizQuestion",
    "ReferenceChunk",
    "RefreshToken",
    "Role",
    "Rubric",
    "RubricCriterion",
    "User",
    "competency_level",
    "lesson_competencies",
    "role_permissions",
    "user_roles",
]
