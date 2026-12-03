"""Deterministic fake LLM client.

Each output schema is answered by a responder function, keyed by the schema class name.
Tests pass scripted responders to cover every graph branch; the default demo responders
(`fieldops.ai.agent.fake_policy`) apply simple, documented rules so the application runs
end-to-end without an API key. Fake output is recorded with provider "fake" everywhere.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from fieldops.ai.providers.base import BaseStructuredClient, LLMError, Message


@dataclass(frozen=True, slots=True)
class FakeCall:
    schema: type[BaseModel]
    system: str
    messages: tuple[Message, ...]

    @property
    def prompt(self) -> str:
        return "\n".join(m.content for m in self.messages)


# Returns tool arguments (a model or a raw dict, possibly invalid on purpose) or raises.
Responder = Callable[[FakeCall], BaseModel | dict[str, Any]]


class FakeLLMClient(BaseStructuredClient):
    provider = "fake"

    def __init__(self, responders: Mapping[str, Responder]) -> None:
        super().__init__(model="fake-main", fast_model="fake-fast")
        self.responders = dict(responders)
        self.calls: list[FakeCall] = []

    async def _call(
        self,
        *,
        model: str,
        system: str,
        messages: list[Message],
        tool: tuple[str, str, dict[str, Any]],
        schema: type[BaseModel],
    ) -> tuple[Any, int, int]:
        call = FakeCall(schema, system, tuple(messages))
        self.calls.append(call)
        responder = self.responders.get(schema.__name__)
        if responder is None:
            raise LLMError(f"Fake LLM has no responder for {schema.__name__}.")
        output = responder(call)
        arguments = output.model_dump(mode="json") if isinstance(output, BaseModel) else output
        prompt_tokens = (len(system) + len(call.prompt)) // 4  # rough estimate, fake only
        return arguments, prompt_tokens, len(str(arguments)) // 4
