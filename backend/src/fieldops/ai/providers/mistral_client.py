"""Mistral chat adapter (native SDK)."""

from typing import Any

from mistralai.client import Mistral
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
        # Mistral has no "this specific tool" choice; "any" with a single tool is equivalent.
        "tool_choice": "any",
    }


def extract(response: Any, tool_name: str) -> tuple[Any, int, int]:
    message = response.choices[0].message
    for call in message.tool_calls or []:
        if call.function.name == tool_name:
            usage = response.usage
            return call.function.arguments, usage.prompt_tokens, usage.completion_tokens
    raise LLMError("Mistral response contained no tool call.")


class MistralClient(BaseStructuredClient):
    provider = "mistral"

    def __init__(
        self, *, api_key: str, model: str, fast_model: str, timeout: float, max_tokens: int
    ) -> None:
        super().__init__(model=model, fast_model=fast_model)
        self._client = Mistral(api_key=api_key, timeout_ms=int(timeout * 1000))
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
        response = await self._client.chat.complete_async(**request)
        if response is None:
            raise LLMError("Mistral returned an empty response.")
        return extract(response, tool[0])
