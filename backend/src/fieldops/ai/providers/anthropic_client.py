"""Anthropic Messages API adapter (native SDK)."""

from typing import Any

from anthropic import AsyncAnthropic
from pydantic import BaseModel

from fieldops.ai.providers.base import BaseStructuredClient, LLMError, Message


def build_request(
    *,
    model: str,
    system: str,
    messages: list[Message],
    tool: tuple[str, str, dict[str, Any]],
    max_tokens: int,
) -> dict[str, Any]:
    name, description, schema = tool
    return {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": m.role, "content": m.content} for m in messages],
        "tools": [{"name": name, "description": description, "input_schema": schema}],
        "tool_choice": {"type": "tool", "name": name},
    }


def extract(response: Any, tool_name: str) -> tuple[Any, int, int]:
    for block in response.content:
        if getattr(block, "type", None) == "tool_use" and block.name == tool_name:
            usage = response.usage
            return block.input, usage.input_tokens, usage.output_tokens
    raise LLMError("Anthropic response contained no tool call.")


class AnthropicClient(BaseStructuredClient):
    provider = "anthropic"

    def __init__(
        self, *, api_key: str, model: str, fast_model: str, timeout: float, max_tokens: int
    ) -> None:
        super().__init__(model=model, fast_model=fast_model)
        self._client = AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=2)
        self._max_tokens = max_tokens

    async def _call(
        self,
        *,
        model: str,
        system: str,
        messages: list[Message],
        tool: tuple[str, str, dict[str, Any]],
        schema: type[BaseModel],
    ) -> tuple[Any, int, int]:
        request = build_request(
            model=model, system=system, messages=messages, tool=tool, max_tokens=self._max_tokens
        )
        response = await self._client.messages.create(**request)
        return extract(response, tool[0])
