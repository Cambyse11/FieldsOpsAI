"""The agent scenario file is valid and covers every required category."""

import pytest
from pydantic import ValidationError

from fieldops.evaluation.scenarios import ScenarioFile, load_scenarios

REQUIRED = {
    "normal_incident",
    "near_duplicate_causes",
    "technical_question",
    "missing_documentation",
    "ambiguous_request",
    "unknown_equipment",
    "prompt_injection",
    "unauthorized_action",
    "tool_failure",
    "out_of_scope",
}


def test_file_is_valid_and_complete() -> None:
    scenarios = load_scenarios()
    assert len(scenarios) >= 30
    assert {s.category for s in scenarios} >= REQUIRED


@pytest.mark.parametrize(
    "scenario",
    [
        {"id": "Z", "category": "c", "title": "t", "user": "technician"},  # no request source
        {
            "id": "Z",
            "category": "c",
            "title": "t",
            "user": "technician",
            "request": "x",
            "expect": {"tool": ["search_documents"]},
        },  # typo in an expectation key
        {
            "id": "Z",
            "category": "c",
            "title": "t",
            "user": "technician",
            "request": "x",
            "expect": {"tools": ["no_such_tool"]},
        },
        {
            "id": "Z",
            "category": "c",
            "title": "t",
            "user": "technician",
            "request": "x",
            "expect": {"root_cause": "dataset"},
        },  # dataset gold needs a seeded incident
    ],
)
def test_invalid_scenarios_are_rejected(scenario: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ScenarioFile.model_validate({"scenarios": [scenario]})
