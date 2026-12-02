"""Role-based access control policy.

The policy is a static, code-reviewed matrix (see docs/security.md for the trade-off versus
table-driven permissions). It is the single source of truth used by HTTP routes, agent
tools and the MCP server alike.
"""

import uuid
from enum import StrEnum
from typing import Final

from fieldops.modules.interventions.enums import RiskLevel


class Role(StrEnum):
    ADMIN = "ADMIN"
    ENGINEER = "ENGINEER"
    TECHNICIAN = "TECHNICIAN"


class Clearance(StrEnum):
    """Document classification a user may read. Ordered from least to most sensitive."""

    INTERNAL = "INTERNAL"
    RESTRICTED = "RESTRICTED"


class Permission(StrEnum):
    EQUIPMENT_READ = "equipment:read"
    INCIDENTS_READ = "incidents:read"
    INCIDENTS_CREATE = "incidents:create"
    INCIDENTS_UPDATE = "incidents:update"
    DOCUMENTS_READ = "documents:read"
    DOCUMENTS_UPLOAD = "documents:upload"
    DOCUMENTS_MANAGE = "documents:manage"
    INTERVENTIONS_READ = "interventions:read"
    INTERVENTIONS_PROPOSE = "interventions:propose"
    INTERVENTIONS_APPROVE = "interventions:approve"
    AGENT_RUN = "agent:run"
    MCP_USE = "mcp:use"
    ANALYTICS_READ = "analytics:read"
    OBSERVABILITY_READ = "observability:read"
    AUDIT_READ = "audit:read"
    USERS_MANAGE = "users:manage"
    EVALUATIONS_RUN = "evaluations:run"


_TECHNICIAN: Final = frozenset(
    {
        Permission.EQUIPMENT_READ,
        Permission.INCIDENTS_READ,
        Permission.INCIDENTS_CREATE,
        Permission.INCIDENTS_UPDATE,
        Permission.DOCUMENTS_READ,
        Permission.INTERVENTIONS_READ,
        Permission.INTERVENTIONS_PROPOSE,
        Permission.AGENT_RUN,
        Permission.MCP_USE,
        Permission.ANALYTICS_READ,
    }
)
_ENGINEER: Final = _TECHNICIAN | {
    Permission.DOCUMENTS_UPLOAD,
    Permission.DOCUMENTS_MANAGE,
    Permission.INTERVENTIONS_APPROVE,
    Permission.OBSERVABILITY_READ,
}
_ADMIN: Final = _ENGINEER | {
    Permission.AUDIT_READ,
    Permission.USERS_MANAGE,
    Permission.EVALUATIONS_RUN,
}

ROLE_PERMISSIONS: Final[dict[Role, frozenset[Permission]]] = {
    Role.TECHNICIAN: _TECHNICIAN,
    Role.ENGINEER: _ENGINEER,
    Role.ADMIN: _ADMIN,
}

# Highest intervention risk each role may approve (None = may not approve at all).
_MAX_APPROVABLE_RISK: Final[dict[Role, RiskLevel | None]] = {
    Role.TECHNICIAN: None,
    Role.ENGINEER: RiskLevel.MEDIUM,
    Role.ADMIN: RiskLevel.HIGH,
}
_RISK_ORDER: Final = (RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH)


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[role]


def can_read_classification(clearance: Clearance, classification: Clearance) -> bool:
    order = list(Clearance)
    return order.index(classification) <= order.index(clearance)


def default_clearance(role: Role) -> Clearance:
    return Clearance.INTERNAL if role is Role.TECHNICIAN else Clearance.RESTRICTED


class ApprovalDenial(StrEnum):
    MISSING_PERMISSION = "missing_permission"
    RISK_TOO_HIGH = "risk_too_high_for_role"
    SELF_APPROVAL = "requester_cannot_approve"


def check_approval(
    *,
    approver_id: uuid.UUID,
    approver_role: Role,
    requester_id: uuid.UUID,
    risk_level: RiskLevel,
) -> ApprovalDenial | None:
    """Return why an approval is not allowed, or None if it is.

    Returning a reason (rather than a bool) lets the API and the audit log say *why*.
    """
    if not has_permission(approver_role, Permission.INTERVENTIONS_APPROVE):
        return ApprovalDenial.MISSING_PERMISSION
    max_risk = _MAX_APPROVABLE_RISK[approver_role]
    if max_risk is None or _RISK_ORDER.index(risk_level) > _RISK_ORDER.index(max_risk):
        return ApprovalDenial.RISK_TOO_HIGH
    if approver_id == requester_id:
        return ApprovalDenial.SELF_APPROVAL
    return None
