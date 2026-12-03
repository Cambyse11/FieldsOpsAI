"""OpenAI Chat Completions adapter (native SDK). Also fits OpenAI-compatible endpoints."""

from typing import Any

from openai import AsyncOpenAI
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
        "max_completion_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system},
            *({"role": m.role, "content": m.content} for m in messages),
        ],
        "tools": [
            {
                "type": "function",
                "function": {"name": name, "description": description, "parameters": schema},
            }
        ],
        "tool_choice": {"type": "function", "function": {"name": name}},
    }


def extract(response: Any, tool_name: str) -> tuple[Any, int, int]:
    message = response.choices[0].message
    for call in message.tool_calls or []:
        if call.function.name == tool_name:
            usage = response.usage
            return call.function.arguments, usage.prompt_tokens, usage.completion_tokens
    raise LLMError("OpenAI response contained no tool call.")


class OpenAIClient(BaseStructuredClient):
    provider = "openai"

    def __init__(
        self, *, api_key: str, model: str, fast_model: str, timeout: float, max_tokens: int
    ) -> None:
        super().__init__(model=model, fast_model=fast_model)
        self._client = AsyncOpenAI(api_key=api_key, timeout=timeout, max_retries=2)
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
        response = await self._client.chat.completions.create(**request)
        return extract(response, tool[0])
