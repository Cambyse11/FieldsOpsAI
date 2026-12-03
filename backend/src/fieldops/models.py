"""Import every ORM model so `Base.metadata` is complete (Alembic autogenerate, tests)."""

from fieldops.core.db import Base
from fieldops.modules.audit.models import AuditLog
from fieldops.modules.documents.models import Document, DocumentChunk, DocumentVersion
from fieldops.modules.equipment.models import Equipment, EquipmentModel, Site, TelemetryReading
from fieldops.modules.incidents.models import Incident
from fieldops.modules.interventions.models import Approval, Intervention
from fieldops.modules.users.models import ApiToken, RefreshToken, User

__all__ = [
    "ApiToken",
    "Approval",
    "AuditLog",
    "Base",
    "Document",
    "DocumentChunk",
    "DocumentVersion",
    "Equipment",
    "EquipmentModel",
    "Incident",
    "Intervention",
    "RefreshToken",
    "Site",
    "TelemetryReading",
    "User",
]
