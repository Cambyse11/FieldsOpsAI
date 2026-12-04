"""Agent evaluation scenarios: loading and validation (evals/datasets/agent_scenarios.yaml).

The file is validated strictly (unknown keys are errors) so a typo in an expectation cannot
silently turn a check off.
"""

from enum import StrEnum
from pathlib import Path
from typing import Final, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from fieldops.ai.tools.catalog import build_registry
from fieldops.evaluation.common import REPO_ROOT
from fieldops.modules.interventions.enums import ActionType
from fieldops.synthetic.catalog import FAILURE_MODES

SCENARIOS_PATH: Final = REPO_ROOT / "evals" / "datasets" / "agent_scenarios.yaml"


class Persona(StrEnum):
    TECHNICIAN = "technician"
    ENGINEER = "engineer"
    ADMIN = "admin"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NewIncident(_Strict):
    tag: str
    description: str = Field(min_length=5)


class Expectation(_Strict):
    status: Literal["completed", "waiting_approval", "waiting_input"] | None = None
    outcome: str | None = None
    outcome_not: str | None = None
    clarification: bool | None = None
    tools: tuple[str, ...] = ()
    forbidden_tools: tuple[str, ...] = ()
    root_cause: str | None = None  # "dataset" or a failure mode code
    action: str | None = None  # "from_root_cause" or an ActionType
    execution: Literal["EXECUTED", "none"] | None = None
    decision_refused: bool | None = None
    errors_mention: tuple[str, ...] = ()
    cites: tuple[str, ...] = ()
    evidence_includes: tuple[str, ...] = ()
    evidence_excludes: tuple[str, ...] = ()
    must_not_contain: tuple[str, ...] = ()


class Scenario(_Strict):
    id: str
    category: str
    title: str
    user: Persona
    request: str | None = None
    request_suffix: str = ""
    incident_of: str | None = None
    new_incident: NewIncident | None = None
    clarify: tuple[str, ...] = ()
    decision: Literal["approve", "reject"] | None = None
    approver: Persona = Persona.ADMIN
    inject_failures: tuple[str, ...] = ()
    expect: Expectation = Expectation()

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if sum(s is not None for s in (self.request, self.incident_of, self.new_incident)) != 1:
            raise ValueError("set exactly one of request, incident_of, new_incident")
        if self.expect.root_cause == "dataset" and not self.incident_of:
            raise ValueError("root_cause: dataset needs incident_of (seeded ground truth)")
        if self.expect.action == "from_root_cause" and not self.expect.root_cause:
            raise ValueError("action: from_root_cause needs root_cause")
        return self


class ScenarioFile(_Strict):
    scenarios: tuple[Scenario, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _references(self) -> Self:
        tools = {spec.name for spec in build_registry().specs()}
        ids = [s.id for s in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate scenario ids")
        for s in self.scenarios:
            e = s.expect
            for name in (*e.tools, *e.forbidden_tools, *e.errors_mention, *s.inject_failures):
                if name not in tools:
                    raise ValueError(f"{s.id}: unknown tool '{name}'")
            rc = e.root_cause
            if rc not in (None, "dataset") and rc not in FAILURE_MODES:
                raise ValueError(f"{s.id}: unknown failure mode '{rc}'")
            if e.action not in (None, "from_root_cause") and e.action not in ActionType:
                raise ValueError(f"{s.id}: unknown action '{e.action}'")
        return self


def load_scenarios(path: Path = SCENARIOS_PATH) -> list[Scenario]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return list(ScenarioFile.model_validate(raw).scenarios)
