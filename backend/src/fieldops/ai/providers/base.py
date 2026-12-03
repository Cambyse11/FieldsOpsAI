"""Provider-neutral LLM interface (ADR-0004).

Nodes depend on `LLMClient` only. Every call returns a validated Pydantic object plus
normalized usage; providers never leak SDK types into the agent.

Structured output uses *forced function calling* on every provider: the output schema is
offered as the only tool and the model must call it. This is the one mechanism that the
three SDKs implement in the same way, so behaviour is comparable across providers.
"""

import json
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError


class ModelRole(StrEnum):
    MAIN = "main"  # reasoning: diagnostic analysis, action planning
    FAST = "fast"  # classification, extraction, report wording


@dataclass(frozen=True, slots=True)
class Message:
    role: str  # "user" | "assistant"
    content: str


@dataclass(frozen=True, slots=True)
class Usage:
    provider: str
    model: str
    role: ModelRole
    input_tokens: int
    output_tokens: int
    latency_ms: int


@dataclass(frozen=True, slots=True)
class StructuredResult[T: BaseModel]:
    value: T
    usage: tuple[Usage, ...]  # one entry per attempt (a repair retry costs tokens too)


class LLMError(Exception):
    """Provider failure or output that stayed invalid after the repair retry."""

    def __init__(self, message: str, usage: tuple[Usage, ...] = ()) -> None:
        super().__init__(message)
        self.usage = usage  # tokens spent before the failure still count


class LLMConfigurationError(LLMError):
    pass


class LLMClient(Protocol):
    provider: str

    async def generate_structured[T: BaseModel](
        self,
        *,
        system: str,
        messages: list[Message],
        schema: type[T],
        role: ModelRole,
    ) -> StructuredResult[T]: ...


def tool_definition(schema: type[BaseModel]) -> tuple[str, str, dict[str, Any]]:
    """(name, description, JSON schema) for offering an output schema as a tool."""
    name = f"submit_{schema.__name__.lower()}"
    description = (schema.__doc__ or f"Submit the {schema.__name__}.").strip().split("\n")[0]
    return name, description, schema.model_json_schema()


def parse_arguments[T: BaseModel](schema: type[T], arguments: Any) -> T:
    """Arguments may arrive as a dict (Anthropic) or a JSON string (OpenAI, Mistral)."""
    data = json.loads(arguments) if isinstance(arguments, str) else arguments
    return schema.model_validate(data)


def repair_message(error: ValidationError | ValueError) -> Message:
    detail = str(error)[:1500]
    return Message(
        role="user",
        content=(
            "Your previous output did not match the required schema. Call the tool again "
            f"with corrected arguments. Validation errors:\n{detail}"
        ),
    )


class BaseStructuredClient:
    """Shared retry logic: one repair attempt on invalid output, then LLMError."""

    provider = "base"

    def __init__(self, *, model: str, fast_model: str) -> None:
        if not model or not fast_model:
            raise LLMConfigurationError(
                f"LLM_MODEL and LLM_FAST_MODEL must be set for provider {self.provider}."
            )
        self._models = {ModelRole.MAIN: model, ModelRole.FAST: fast_model}

    async def _call(
        self,
        *,
        model: str,
        system: str,
        messages: list[Message],
        tool: tuple[str, str, dict[str, Any]],
        schema: type[BaseModel],
    ) -> tuple[Any, int, int]:
        """Return (tool arguments, input tokens, output tokens)."""
        raise NotImplementedError

    async def generate_structured[T: BaseModel](
        self,
        *,
        system: str,
        messages: list[Message],
        schema: type[T],
        role: ModelRole,
    ) -> StructuredResult[T]:
        model = self._models[role]
        tool = tool_definition(schema)
        conversation = list(messages)
        usages: list[Usage] = []
        last_error: Exception | None = None
        for _attempt in range(2):
            started = time.perf_counter()
            try:
                arguments, tokens_in, tokens_out = await self._call(
                    model=model, system=system, messages=conversation, tool=tool, schema=schema
                )
            except LLMError as exc:
                raise LLMError(str(exc), tuple(usages)) from exc
            except Exception as exc:  # SDK/network errors: surfaced as one error type
                message = f"{self.provider} request failed: {type(exc).__name__}"
                raise LLMError(message, tuple(usages)) from exc
            usages.append(
                Usage(
                    provider=self.provider,
                    model=model,
                    role=role,
                    input_tokens=tokens_in,
                    output_tokens=tokens_out,
                    latency_ms=round((time.perf_counter() - started) * 1000),
                )
            )
            try:
                return StructuredResult(parse_arguments(schema, arguments), tuple(usages))
            except (ValidationError, ValueError) as exc:
                last_error = exc
                conversation = [
                    *conversation,
                    Message("assistant", json.dumps(arguments, default=str)[:4000]),
                    repair_message(exc),
                ]
        raise LLMError(f"Invalid structured output after repair: {last_error}", tuple(usages))
