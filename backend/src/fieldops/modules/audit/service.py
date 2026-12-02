"""Audit trail. Entries are added to the caller's session so they commit (or roll back)
atomically with the action they describe."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from fieldops.core.request_context import get_request_id
from fieldops.modules.audit.models import ActorType, AuditLog


def record_audit(
    session: AsyncSession,
    *,
    action: str,
    actor_type: ActorType = ActorType.USER,
    actor_user_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_type=actor_type,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
            request_id=get_request_id(),
        )
    )
