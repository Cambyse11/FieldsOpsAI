from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from fieldops.modules.incidents.enums import IncidentStatus, IncidentType, Severity


class IncidentSummary(BaseModel):
    reference: str
    equipment_tag: str
    type: IncidentType
    severity: Severity
    status: IncidentStatus
    opened_at: datetime
    resolved_at: datetime | None


class IncidentDetail(IncidentSummary):
    description: str
    root_cause: str | None
    resolution: str | None
    reported_by: str  # reporter's full name


class IncidentCreate(BaseModel):
    equipment_tag: str = Field(pattern=r"^EQ-\d{3,5}$")
    type: IncidentType
    severity: Severity
    description: str = Field(min_length=10, max_length=4000)


class IncidentUpdate(BaseModel):
    status: IncidentStatus
    root_cause: str | None = Field(default=None, max_length=4000)
    resolution: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _resolution_requires_cause(self) -> IncidentUpdate:
        if self.status is IncidentStatus.RESOLVED and not (self.root_cause and self.resolution):
            raise ValueError("Resolving an incident requires root_cause and resolution.")
        return self
