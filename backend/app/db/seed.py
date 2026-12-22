"""Idempotent database seeding: RBAC, curriculum, demo users, datasets.

Run with:  python -m app.db.seed
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.permissions import PERMISSIONS, ROLE_DESCRIPTIONS, ROLE_PERMISSIONS
from app.core.security import hash_password
from app.db.session import session_scope
from app.models.curriculum import Programme
from app.models.dataset import Dataset
from app.models.identity import Permission, Role, User
from app.services import curriculum_service, dataset_service

SEED_DIR = Path(__file__).resolve().parent / "seed_data"
LEGACY_FILE = SEED_DIR / "curriculum_bootcamp.json"

COMPETENCIES: list[dict[str, str]] = [
    {"code": "DATA.LITERACY", "name": "Football data literacy", "domain": "data",
     "description": "Representing football entities as structured records with clear fields and types."},
    {"code": "DATA.JSON", "name": "JSON structures", "domain": "data",
     "description": "Reading and writing valid JSON, including nested match and event structures."},
    {"code": "DATA.SCHEMA", "name": "Schemas and data quality", "domain": "data",
     "description": "Validating records, handling nulls, duplicates and inconsistent labels."},
    {"code": "PY.ESSENTIALS", "name": "Python essentials", "domain": "python",
     "description": "Variables, types, operators and safe numeric handling."},
    {"code": "PY.DATA_STRUCTURES", "name": "Python data structures", "domain": "python",
     "description": "Lists, dictionaries, conditions and loops over football records."},
    {"code": "PY.FUNCTIONS_DEBUGGING", "name": "Functions, files and debugging", "domain": "python",
     "description": "Reusable functions, file handling, exceptions and systematic debugging."},
    {"code": "PY.PANDAS", "name": "Pandas and NumPy", "domain": "python",
     "description": "DataFrames, filtering, grouping, aggregation and cleaning."},
    {"code": "PY.APIS_SQL", "name": "APIs and relational databases", "domain": "sql",
     "description": "HTTP/JSON interfaces, tables, keys, joins and SELECT queries."},
    {"code": "STAT.DESCRIPTIVE", "name": "Descriptive statistics", "domain": "statistics",
     "description": "Mean, median, spread, percentiles and sample size reasoning."},
    {"code": "STAT.PER90", "name": "Performance metrics and per-90", "domain": "analytics",
     "description": "Normalising performance metrics over playing time."},
    {"code": "TACTICS.TEAM_ANALYTICS", "name": "Tactical and team analytics", "domain": "tactics",
     "description": "Progression, pressing, field tilt, transitions and structures."},
    {"code": "RECRUIT.PROFILING", "name": "Recruitment profiling", "domain": "recruitment",
     "description": "Position groups, role profiles, percentile comparison and shortlists."},
    {"code": "ANALYTICS.REPORTING", "name": "Match analysis and reporting", "domain": "analytics",
     "description": "Evidence-led match reports with context, action and limitations."},
    {"code": "VIZ.DASHBOARDS", "name": "Visualisation and dashboards", "domain": "analytics",
     "description": "Communicating football data with clear, honest visuals."},
    {"code": "ML.FOUNDATIONS", "name": "Machine learning foundations", "domain": "ml",
     "description": "Features, targets, regression, classification and clustering."},
    {"code": "CAPSTONE.PIPELINE", "name": "Capstone data pipeline", "domain": "general",
     "description": "Integrating ingestion, processing, analysis and recommendations."},
]

# Positional mapping of the 17 legacy lessons to competency codes.
LESSON_COMPETENCIES: list[list[str]] = [
    ["DATA.LITERACY"],
    ["DATA.JSON"],
    ["DATA.JSON", "DATA.LITERACY"],
    ["DATA.SCHEMA"],
    ["PY.ESSENTIALS"],
    ["PY.DATA_STRUCTURES"],
    ["PY.FUNCTIONS_DEBUGGING"],
    ["PY.PANDAS"],
    ["PY.APIS_SQL"],
    ["STAT.DESCRIPTIVE"],
    ["STAT.PER90", "STAT.DESCRIPTIVE"],
    ["TACTICS.TEAM_ANALYTICS"],
    ["RECRUIT.PROFILING", "STAT.PER90"],
    ["ANALYTICS.REPORTING"],
    ["VIZ.DASHBOARDS"],
    ["ML.FOUNDATIONS"],
    ["CAPSTONE.PIPELINE"],
]


def seed_rbac(db: Session) -> None:
    permissions: dict[str, Permission] = {}
    for code, description in PERMISSIONS.items():
        permission = db.scalar(select(Permission).where(Permission.code == code))
        if permission is None:
            permission = Permission(code=code, description=description)
            db.add(permission)
            db.flush()
        else:
            permission.description = description
        permissions[code] = permission
    db.flush()

    for role_name, codes in ROLE_PERMISSIONS.items():
        role = db.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            role = Role(name=role_name, description=ROLE_DESCRIPTIONS.get(role_name, ""))
            db.add(role)
            db.flush()
        else:
            role.description = ROLE_DESCRIPTIONS.get(role_name, role.description)
        role.permissions = [permissions[code] for code in codes]
    db.flush()


def get_role(db: Session, name: str) -> Role:
    role = db.scalar(select(Role).where(Role.name == name))
    if role is None:
        raise RuntimeError(f"Role '{name}' is missing; run seed_rbac first.")
    return role


def ensure_user(
    db: Session, *, email: str, password: str, full_name: str, role_names: list[str]
) -> User:
    normalized = email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized))
    if user is not None:
        return user
    user = User(
        email=normalized,
        hashed_password=hash_password(password),
        full_name=full_name,
        is_active=True,
        roles=[get_role(db, name) for name in role_names],
    )
    db.add(user)
    db.flush()
    return user


QUESTION_COMPETENCY_HINTS: list[tuple[tuple[str, ...], str]] = [
    (("json", "array", "object"), "DATA.JSON"),
    (("sql", "join", "primary key", "foreign key", "table"), "PY.APIS_SQL"),
    (("per 90", "per-90", "normalis", "normaliz"), "STAT.PER90"),
    (("median", "mean", "percentile", "sample", "spread"), "STAT.DESCRIPTIVE"),
    (("null", "schema", "duplicat", "validat", "provenance"), "DATA.SCHEMA"),
    (("recommend", "report", "evidence"), "ANALYTICS.REPORTING"),
    (("pandas", "dataframe", "groupby", "group"), "PY.PANDAS"),
    (("function", "exception", "file", "debug"), "PY.FUNCTIONS_DEBUGGING"),
    (("list", "dict", "loop", "condition"), "PY.DATA_STRUCTURES"),
    (("variable", "operator", "string", "number", "boolean"), "PY.ESSENTIALS"),
    (("machine learning", "feature", "target", "regression", "classif", "cluster"), "ML.FOUNDATIONS"),
    (("dashboard", "visual", "chart", "matplotlib", "plotly"), "VIZ.DASHBOARDS"),
    (("press", "tilt", "tactic", "progression", "transition"), "TACTICS.TEAM_ANALYTICS"),
    (("recruit", "scout", "profile"), "RECRUIT.PROFILING"),
]


def competency_for_question(question: dict) -> str:
    text = str(question.get("q") or "").lower()
    for keywords, code in QUESTION_COMPETENCY_HINTS:
        if any(keyword in text for keyword in keywords):
            return code
    return "DATA.LITERACY"


def build_outline_from_legacy(legacy: dict) -> dict:
    """Transform the extracted legacy dashboard content into the canonical outline."""
    programme = dict(legacy["programme"])
    programme.setdefault("level", "beginner")
    programme.setdefault("is_published", True)
    week_themes = {int(k): v for k, v in (legacy.get("week_themes") or {}).items()}

    modules: dict[int, dict] = {}
    for item in legacy.get("modules", []):
        week = int(item.get("week") or 1)
        theme = week_themes.get(week, f"Week {week}")
        module = modules.setdefault(
            week,
            {
                "slug": f"week-{week}",
                "title": f"Week {week} — {theme}",
                "description": theme,
                "position": week,
                "is_published": True,
                "lessons": [],
            },
        )
        blocks = [
            {"kind": "concept", "title": "Core concept", "body": item.get("learn", "")},
            {"kind": "football_application", "title": "Football application",
             "body": item.get("football", "")},
            {"kind": "code_example", "title": "Worked example", "body": "",
             "code": item.get("code", "")},
            {"kind": "exercise", "title": "Practice exercise", "body": item.get("exercise", "")},
            {"kind": "deliverable", "title": "Expected deliverable",
             "body": item.get("deliverable", "")},
        ]
        lesson_index = sum(len(m["lessons"]) for m in modules.values()) + 1
        competencies = LESSON_COMPETENCIES[(lesson_index - 1) % len(LESSON_COMPETENCIES)]
        module["lessons"].append(
            {
                "slug": curriculum_service.slugify(str(item.get("title", "lesson"))),
                "title": item.get("title", ""),
                "topic": item.get("topic", ""),
                "objective": item.get("goal", ""),
                "estimated_minutes": 45,
                "position": len(module["lessons"]) + 1,
                "is_published": True,
                "competency_codes": competencies,
                "blocks": blocks,
            }
        )

    quizzes = [
        {
            "slug": "bootcamp-knowledge-check",
            "title": "SFD knowledge check — foundations",
            "description": "Ten-question formative assessment across the four-week programme.",
            "kind": "knowledge_check",
            "passing_percentage": 60,
            "max_attempts": 3,
            "questions": [
                {
                    "kind": "multiple_choice",
                    "prompt": question.get("q", ""),
                    "options": list(question.get("o") or []),
                    "correct_index": question.get("a"),
                    "explanation": question.get("e", ""),
                    "points": 1.0,
                    "position": index,
                    "competency_code": competency_for_question(question),
                }
                for index, question in enumerate(legacy.get("questions", []), start=1)
            ],
        }
    ]

    projects = [
        {
            "slug": curriculum_service.slugify(str(project.get("title", "project"))),
            "title": project.get("title", ""),
            "description": project.get("desc", ""),
            "brief": project.get("desc", ""),
            "checklist": list(project.get("checks") or []),
            "position": index,
            "is_published": True,
            "required_for_completion": index == len(legacy.get("projects", [])),
        }
        for index, project in enumerate(legacy.get("projects", []), start=1)
    ]

    return {
        "programme": programme,
        "competencies": COMPETENCIES,
        "modules": [modules[key] for key in sorted(modules)],
        "quizzes": quizzes,
        "projects": projects,
    }


def seed_curriculum(db: Session, *, force: bool = False) -> dict:
    legacy = json.loads(LEGACY_FILE.read_text(encoding="utf-8"))
    outline = build_outline_from_legacy(legacy)
    slug = outline["programme"]["slug"]
    existing = db.scalar(select(Programme).where(Programme.slug == slug))
    if existing is not None and not force:
        return {
            "skipped": True,
            "programme_slug": slug,
            "modules": len(existing.modules),
            "lessons": curriculum_service.count_lessons(existing),
        }
    return curriculum_service.import_outline(db, outline, replace_existing=force)


SAMPLE_PLAYERS = [
    ("SFD-001", "A. Mensah", "GK", "2001-03-14", "Ghana", "Right", 189, "Scorpions FC", 450000),
    ("SFD-002", "L. Okoro", "RB", "2000-07-02", "Nigeria", "Right", 178, "Scorpions FC", 620000),
    ("SFD-003", "T. Mbeki", "CB", "1999-11-23", "South Africa", "Right", 186, "Scorpions FC", 700000),
    ("SFD-004", "J. Van Wyk", "CB", "1998-01-19", "South Africa", "Left", 184, "Scorpions FC", 540000),
    ("SFD-005", "K. Asare", "LB", "2002-05-30", "Ghana", "Left", 175, "Scorpions FC", 480000),
    ("SFD-006", "M. Diallo", "DM", "2000-09-12", "Senegal", "Right", 183, "Scorpions FC", 810000),
    ("SFD-007", "P. Ndlovu", "CM", "2001-02-08", "Zimbabwe", "Right", 177, "Scorpions FC", 760000),
    ("SFD-008", "S. Kamara", "CM", "2003-06-21", "Sierra Leone", "Right", 179, "Scorpions FC", 950000),
    ("SFD-009", "D. Osei", "RW", "2002-12-01", "Ghana", "Left", 172, "Scorpions FC", 1100000),
    ("SFD-010", "B. Traore", "LW", "2001-04-17", "Mali", "Right", 174, "Scorpions FC", 1250000),
    ("SFD-011", "E. Chikwa", "ST", "1999-08-05", "Zambia", "Right", 185, "Scorpions FC", 1600000),
    ("SFD-012", "N. Mbatha", "ST", "2004-01-27", "South Africa", "Right", 181, "Scorpions FC", 900000),
]


def build_sample_datasets() -> list[dict]:
    """Deterministic synthetic football datasets (no external data licence needed)."""
    import csv
    import io
    import random

    rng = random.Random(42)

    players_buf = io.StringIO()
    writer = csv.writer(players_buf, lineterminator="\n")
    writer.writerow(
        ["player_id", "player_name", "position", "date_of_birth", "nationality",
         "preferred_foot", "height_cm", "club", "market_value_eur"]
    )
    for row in SAMPLE_PLAYERS:
        writer.writerow(row)

    stats_buf = io.StringIO()
    writer = csv.writer(stats_buf, lineterminator="\n")
    writer.writerow(
        ["player_id", "match_id", "team", "position", "minutes", "goals", "assists",
         "passes_completed", "passes_attempted", "shots", "tackles", "interceptions"]
    )
    for match_index in range(1, 4):
        match_id = f"SFD-M00{match_index}"
        for player_id, _name, position, *_rest in SAMPLE_PLAYERS:
            minutes = rng.choice([90, 90, 78, 65, 45, 90])
            passes_attempted = rng.randint(8, 45)
            passes_completed = max(0, passes_attempted - rng.randint(0, 9))
            writer.writerow(
                [
                    player_id, match_id, "Scorpions FC", position, minutes,
                    0 if position == "GK" else rng.randint(0, 2),
                    0 if position == "GK" else rng.randint(0, 2),
                    passes_completed, passes_attempted,
                    0 if position in ("GK", "CB") else rng.randint(0, 5),
                    rng.randint(0, 7) if position != "ST" else rng.randint(0, 2),
                    rng.randint(0, 6) if position not in ("ST", "RW", "LW") else rng.randint(0, 2),
                ]
            )

    events_buf = io.StringIO()
    writer = csv.writer(events_buf, lineterminator="\n")
    writer.writerow(
        ["event_id", "match_id", "minute", "team", "player_id", "event_type", "outcome", "x", "y"]
    )
    event_types = ["pass", "carry", "shot", "tackle", "interception"]
    event_id = 1
    for match_index in range(1, 4):
        match_id = f"SFD-M00{match_index}"
        for minute in range(1, 91, 2):
            if rng.random() < 0.45:
                continue
            player_id = rng.choice(SAMPLE_PLAYERS)[0]
            writer.writerow(
                [
                    f"E{event_id:04d}", match_id, minute, "Scorpions FC", player_id,
                    rng.choice(event_types), rng.choice(["complete", "complete", "incomplete"]),
                    round(rng.uniform(5, 115), 1), round(rng.uniform(5, 75), 1),
                ]
            )
            event_id += 1

    return [
        {
            "slug": "sfd-player-registry",
            "name": "SFD player registry",
            "file_name": "sfd_players.csv",
            "description": "Player identity master data: position, foot, height, club and market value.",
            "tags": ["players", "registry"],
            "data": players_buf.getvalue().encode("utf-8"),
        },
        {
            "slug": "sfd-player-match-stats",
            "name": "SFD player match stats",
            "file_name": "player_match_stats.csv",
            "description": (
                "Per-player-per-match statistics for three matches "
                "(minutes, passes, goals, defensive actions)."
            ),
            "tags": ["players", "matches", "stats"],
            "data": stats_buf.getvalue().encode("utf-8"),
        },
        {
            "slug": "sfd-match-events",
            "name": "SFD match events",
            "file_name": "match_events.csv",
            "description": "Simplified event feed (pass, carry, shot, tackle, interception) with coordinates.",
            "tags": ["events", "matches"],
            "data": events_buf.getvalue().encode("utf-8"),
        },
    ]


def seed_datasets(db: Session, *, owner_id: uuid.UUID | None = None) -> list[str]:
    created: list[str] = []
    for sample in build_sample_datasets():
        if db.scalar(select(Dataset).where(Dataset.slug == sample["slug"])) is not None:
            continue
        dataset = dataset_service.create_dataset(
            db,
            file_name=sample["file_name"],
            data=sample["data"],
            name=sample["name"],
            description=sample["description"],
            owner_id=owner_id,
            is_public=True,
            tags=sample["tags"],
            slug=sample["slug"],
        )
        created.append(dataset.slug)
    return created


def run_seed(
    *,
    force: bool = False,
    settings: Settings | None = None,
    include_demo: bool | None = None,
) -> dict:
    settings = settings or get_settings()
    with session_scope() as db:
        seed_rbac(db)
        admin = ensure_user(
            db,
            email=settings.bootstrap_admin_email,
            password=settings.bootstrap_admin_password,
            full_name=settings.bootstrap_admin_full_name,
            role_names=["admin"],
        )
        demo_enabled = settings.seed_demo_data if include_demo is None else include_demo
        if demo_enabled and not settings.is_production:
            ensure_user(
                db,
                email="instructor@sfd.academy",
                password="Instructor!2026",
                full_name="SFD Instructor",
                role_names=["instructor"],
            )
            ensure_user(
                db,
                email="learner@sfd.academy",
                password="Learner!2026",
                full_name="SFD Learner",
                role_names=["learner"],
            )
        curriculum = seed_curriculum(db, force=force)
        datasets = seed_datasets(db, owner_id=admin.id)
        db.commit()
        return {
            "rbac": "ok",
            "admin_email": settings.bootstrap_admin_email,
            "curriculum": curriculum,
            "datasets_created": datasets,
        }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Seed the SFD Academy database.")
    parser.add_argument(
        "--force", action="store_true", help="Re-import curriculum content (replaces blocks/quizzes)."
    )
    parser.add_argument("--no-demo", action="store_true", help="Skip demo learner/instructor accounts.")
    args = parser.parse_args()
    summary = run_seed(force=args.force, include_demo=False if args.no_demo else None)
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()



