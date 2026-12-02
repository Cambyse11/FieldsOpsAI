from enum import StrEnum
from typing import Final


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class ActionType(StrEnum):
    """Closed catalog of actions the agent may *propose*. Nothing outside it can be executed."""

    CREATE_WORK_ORDER = "CREATE_WORK_ORDER"
    SCHEDULE_SITE_VISIT = "SCHEDULE_SITE_VISIT"
    REMOTE_RESTART = "REMOTE_RESTART"
    REPLACE_COMPONENT = "REPLACE_COMPONENT"
    FIRMWARE_ROLLBACK = "FIRMWARE_ROLLBACK"


ACTION_RISK: Final[dict[ActionType, RiskLevel]] = {
    ActionType.CREATE_WORK_ORDER: RiskLevel.LOW,
    ActionType.SCHEDULE_SITE_VISIT: RiskLevel.MEDIUM,
    ActionType.REMOTE_RESTART: RiskLevel.MEDIUM,  # takes the device offline briefly
    ActionType.REPLACE_COMPONENT: RiskLevel.HIGH,  # spend + field crew
    ActionType.FIRMWARE_ROLLBACK: RiskLevel.HIGH,  # can brick a device if wrong
}


class InterventionStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    EXECUTING = "EXECUTING"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"


class ApprovalDecision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
