import uuid

import pytest

from fieldops.auth.permissions import (
    ApprovalDenial,
    Clearance,
    Permission,
    Role,
    can_read_classification,
    check_approval,
    default_clearance,
    has_permission,
)
from fieldops.modules.interventions.enums import RiskLevel

REQUESTER = uuid.uuid4()
APPROVER = uuid.uuid4()


@pytest.mark.parametrize(
    ("role", "permission", "expected"),
    [
        (Role.TECHNICIAN, Permission.AGENT_RUN, True),
        (Role.TECHNICIAN, Permission.INTERVENTIONS_APPROVE, False),
        (Role.TECHNICIAN, Permission.DOCUMENTS_UPLOAD, False),
        (Role.TECHNICIAN, Permission.OBSERVABILITY_READ, False),
        (Role.ENGINEER, Permission.INTERVENTIONS_APPROVE, True),
        (Role.ENGINEER, Permission.DOCUMENTS_UPLOAD, True),
        (Role.ENGINEER, Permission.USERS_MANAGE, False),
        (Role.ENGINEER, Permission.AUDIT_READ, False),
        (Role.ADMIN, Permission.USERS_MANAGE, True),
        (Role.ADMIN, Permission.AUDIT_READ, True),
    ],
)
def test_permission_matrix(role: Role, permission: Permission, expected: bool) -> None:
    assert has_permission(role, permission) is expected


def test_roles_are_strictly_nested() -> None:
    technician = {p for p in Permission if has_permission(Role.TECHNICIAN, p)}
    engineer = {p for p in Permission if has_permission(Role.ENGINEER, p)}
    admin = {p for p in Permission if has_permission(Role.ADMIN, p)}

    assert technician < engineer < admin
    assert admin == set(Permission)


def test_technician_cannot_approve_any_intervention() -> None:
    denial = check_approval(
        approver_id=APPROVER,
        approver_role=Role.TECHNICIAN,
        requester_id=REQUESTER,
        risk_level=RiskLevel.LOW,
    )
    assert denial is ApprovalDenial.MISSING_PERMISSION


@pytest.mark.parametrize("risk", [RiskLevel.LOW, RiskLevel.MEDIUM])
def test_engineer_can_approve_up_to_medium_risk(risk: RiskLevel) -> None:
    denial = check_approval(
        approver_id=APPROVER, approver_role=Role.ENGINEER, requester_id=REQUESTER, risk_level=risk
    )
    assert denial is None


def test_engineer_cannot_approve_high_risk() -> None:
    denial = check_approval(
        approver_id=APPROVER,
        approver_role=Role.ENGINEER,
        requester_id=REQUESTER,
        risk_level=RiskLevel.HIGH,
    )
    assert denial is ApprovalDenial.RISK_TOO_HIGH


def test_admin_can_approve_high_risk() -> None:
    denial = check_approval(
        approver_id=APPROVER,
        approver_role=Role.ADMIN,
        requester_id=REQUESTER,
        risk_level=RiskLevel.HIGH,
    )
    assert denial is None


@pytest.mark.parametrize("role", [Role.ENGINEER, Role.ADMIN])
def test_requester_cannot_approve_own_intervention(role: Role) -> None:
    denial = check_approval(
        approver_id=REQUESTER, approver_role=role, requester_id=REQUESTER, risk_level=RiskLevel.LOW
    )
    assert denial is ApprovalDenial.SELF_APPROVAL


def test_clearance_ordering() -> None:
    assert can_read_classification(Clearance.RESTRICTED, Clearance.INTERNAL)
    assert can_read_classification(Clearance.INTERNAL, Clearance.INTERNAL)
    assert not can_read_classification(Clearance.INTERNAL, Clearance.RESTRICTED)


def test_default_clearance_restricts_technicians() -> None:
    assert default_clearance(Role.TECHNICIAN) is Clearance.INTERNAL
    assert default_clearance(Role.ENGINEER) is Clearance.RESTRICTED
