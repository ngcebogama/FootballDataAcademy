"""Administration contracts: audit trail and learner oversight."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.schemas.common import ORMModel


class AuditLogOut(ORMModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str
    ip_address: str
    metadata_json: dict[str, Any]
    created_at: datetime
