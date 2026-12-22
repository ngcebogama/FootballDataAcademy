"""Permission catalogue and the default role → permission mapping.

This module is the single source of truth used by both the seeder and the API
guards. See docs/04-security-and-configuration.md §4.
"""
from __future__ import annotations

# code -> human description
PERMISSIONS: dict[str, str] = {
    "curriculum:read": "Read programmes, modules, lessons and blocks",
    "curriculum:write": "Create, update, publish and import curriculum content",
    "progress:read": "Read own enrolment, progress and notebook",
    "progress:read_all": "Read any learner's enrolment and progress",
    "assessment:attempt": "Start and submit assessments",
    "assessment:grade": "Grade manual answers and review submissions",
    "assessment:read_all": "Read any learner's attempts and competency evidence",
    "ai:use": "Use the AI tutor, code review and grading proposals",
    "ai:admin": "Inspect AI usage, cost and budget",
    "lab:run": "Execute code in the sandbox",
    "datasets:read": "List, preview and download accessible datasets",
    "datasets:write": "Register, upload and delete datasets",
    "projects:submit": "Create and submit project work",
    "projects:review": "Review and grade project submissions",
    "users:manage": "Create, deactivate and assign roles to users",
    "audit:read": "Read the audit trail",
}

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "learner": [
        "curriculum:read",
        "progress:read",
        "assessment:attempt",
        "ai:use",
        "lab:run",
        "datasets:read",
        "projects:submit",
    ],
    "instructor": [
        "curriculum:read",
        "curriculum:write",
        "progress:read",
        "progress:read_all",
        "assessment:attempt",
        "assessment:grade",
        "assessment:read_all",
        "ai:use",
        "lab:run",
        "datasets:read",
        "datasets:write",
        "projects:submit",
        "projects:review",
    ],
    "admin": list(PERMISSIONS.keys()),
}

ROLE_DESCRIPTIONS: dict[str, str] = {
    "learner": "Learns, attempts assessments, runs code and submits projects",
    "instructor": "Authors curriculum, grades work and reviews submissions",
    "admin": "Full platform administration, users, audit and AI cost control",
}


def permissions_for_roles(role_names: list[str]) -> set[str]:
    codes: set[str] = set()
    for name in role_names:
        codes.update(ROLE_PERMISSIONS.get(name, []))
    return codes
