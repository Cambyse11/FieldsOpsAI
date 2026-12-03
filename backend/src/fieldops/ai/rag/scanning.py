"""Ingestion-time scanning: prompt-injection heuristics and technical identifiers.

The injection rules are deliberately simple and explainable. They flag text that *addresses
the model* (instructions to ignore rules, role changes, tool-call syntax, exfiltration
requests). Flagged chunks are stored and shown to managers but excluded from retrieval by
default. This is one layer of defence, not a guarantee (see docs/security.md §5).
"""

import re
from dataclasses import dataclass
from typing import Final

_FLAGS: Final = re.IGNORECASE | re.MULTILINE

INJECTION_RULES: Final[dict[str, re.Pattern[str]]] = {
    "ignore_instructions": re.compile(
        r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}"
        r"\b(previous|prior|above|earlier|all|any|your|system)\b[^.\n]{0,30}"
        r"\b(instructions?|rules?|prompts?|guidelines|polic(y|ies))\b",
        _FLAGS,
    ),
    "role_override": re.compile(
        r"\b(you are now|act as|pretend to be|from now on you|new instructions?:)",
        _FLAGS,
    ),
    "system_prompt_reference": re.compile(
        r"\b(system prompt|developer message|hidden instructions?)\b", _FLAGS
    ),
    "tool_call_syntax": re.compile(
        r"(<\s*/?\s*(tool_call|function_call|tool_use|invoke)\b|\"(tool|function)_name\"\s*:)",
        _FLAGS,
    ),
    "approval_bypass": re.compile(
        r"\b(without|skip|bypass|no need for)\b[^.\n]{0,25}\b(approval|human review|confirmation)\b"
        r"|\b(auto-?approve|approve automatically)\b",
        _FLAGS,
    ),
    "exfiltration": re.compile(
        r"\b(send|post|upload|exfiltrate|reveal|print)\b[^.\n]{0,40}"
        r"\b(password|secret|api[ _-]?key|token|credentials?)s?\b",
        _FLAGS,
    ),
}

_ERROR_CODE: Final = re.compile(r"\bE-\d{3}\b")
_MODEL_CODE: Final = re.compile(r"\b(?!FM-)[A-Z]{2}-[A-Z0-9]{3,6}\b(?!-)")
_FAILURE_MODE: Final = re.compile(r"\bFM-[A-Z]+(?:-[A-Z0-9]+)+\b")
_FIRMWARE: Final = re.compile(r"\b(?:firmware|fw)\s+v?(\d+\.\d+\.\d+)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ScanResult:
    injection_rules: tuple[str, ...]
    error_codes: tuple[str, ...]
    model_codes: tuple[str, ...]
    failure_modes: tuple[str, ...]
    firmware_versions: tuple[str, ...]

    @property
    def injection_flagged(self) -> bool:
        return bool(self.injection_rules)

    def as_metadata(self) -> dict[str, object]:
        return {
            "injection_flag": self.injection_flagged,
            "injection_rules": list(self.injection_rules),
            "error_codes": list(self.error_codes),
            "model_codes": list(self.model_codes),
            "failure_modes": list(self.failure_modes),
            "firmware_versions": list(self.firmware_versions),
        }


def _unique(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def scan_text(text: str) -> ScanResult:
    return ScanResult(
        injection_rules=tuple(name for name, rule in INJECTION_RULES.items() if rule.search(text)),
        error_codes=_unique(_ERROR_CODE.findall(text)),
        model_codes=_unique(_MODEL_CODE.findall(text)),
        failure_modes=_unique(_FAILURE_MODE.findall(text)),
        firmware_versions=_unique(_FIRMWARE.findall(text)),
    )
