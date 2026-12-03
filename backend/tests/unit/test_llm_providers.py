"""Provider adapters (pure request/response mapping), the repair retry and the registry.

No network: SDK responses are stand-ins with the attributes each adapter reads. Live
contract tests against real providers are deliberately not part of the default suite.
"""

import json
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel, SecretStr

from fieldops.ai.agent.schemas import RequestClassification
from fieldops.ai.agent.state import UsageRecord
from fieldops.ai.providers import anthropic_client, mistral_client, openai_client
from fieldops.ai.providers.base import (
    LLMConfigurationError,
    LLMError,
    Message,
    ModelRole,
    tool_definition,
)
from fieldops.ai.providers.fake import FakeCall, FakeLLMClient
from fieldops.ai.providers.registry import estimate_cost_usd, get_llm_client
from fieldops.core.config import LLMProvider, Settings
from fieldops.core.event_loop import run


class Verdict(BaseModel):
    """Submit the verdict."""

    ok: bool
    reason: str


TOOL = tool_definition(Verdict)
MESSAGES = [Message("user", "Is it fine?")]


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_tool_definition_uses_schema_name_and_docstring() -> None:
    name, description, schema = TOOL
    assert name == "submit_verdict"
    assert description == "Submit the verdict."
    assert schema["required"] == ["ok", "reason"]


def test_anthropic_request_forces_the_single_tool() -> None:
    request = anthropic_client.build_request(
        model="m", system="sys", messages=MESSAGES, tool=TOOL, max_tokens=100
    )
    assert request["system"] == "sys"
    assert request["messages"] == [{"role": "user", "content": "Is it fine?"}]
    assert request["tools"][0]["input_schema"] == TOOL[2]
    assert request["tool_choice"] == {"type": "tool", "name": "submit_verdict"}
    assert "temperature" not in request


def test_openai_and_mistral_put_the_system_prompt_first() -> None:
    for module in (openai_client, mistral_client):
        request = module.build_request(
            model="m", system="sys", messages=MESSAGES, tool=TOOL, max_tokens=100
        )
        assert request["messages"][0] == {"role": "system", "content": "sys"}
        assert request["tools"][0]["function"]["parameters"] == TOOL[2]
    assert openai_client.build_request(
        model="m", system="s", messages=MESSAGES, tool=TOOL, max_tokens=1
    )["tool_choice"] == {"type": "function", "function": {"name": "submit_verdict"}}
    assert (
        mistral_client.build_request(
            model="m", system="s", messages=MESSAGES, tool=TOOL, max_tokens=1
        )["tool_choice"]
        == "any"
    )


def test_anthropic_extract_reads_tool_input_and_usage() -> None:
    response = SimpleNamespace(
        content=[
            SimpleNamespace(type="text", text="thinking"),
            SimpleNamespace(type="tool_use", name="submit_verdict", input={"ok": True}),
        ],
        usage=SimpleNamespace(input_tokens=11, output_tokens=7),
    )
    assert anthropic_client.extract(response, "submit_verdict") == ({"ok": True}, 11, 7)
    with pytest.raises(LLMError):
        anthropic_client.extract(SimpleNamespace(content=[], usage=None), "submit_verdict")


@pytest.mark.parametrize("module", [openai_client, mistral_client])
def test_chat_completion_extract(module: Any) -> None:
    call = SimpleNamespace(function=SimpleNamespace(name="submit_verdict", arguments='{"ok":1}'))
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[call]))],
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=3),
    )
    assert module.extract(response, "submit_verdict") == ('{"ok":1}', 5, 3)
    empty = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=None))], usage=None
    )
    with pytest.raises(LLMError):
        module.extract(empty, "submit_verdict")


def _generate(client: FakeLLMClient) -> Any:
    return run(
        client.generate_structured(
            system="s", messages=MESSAGES, schema=Verdict, role=ModelRole.FAST
        )
    )


def test_invalid_output_gets_one_repair_attempt() -> None:
    outputs: list[dict[str, Any] | str] = [{"ok": "maybe"}, json.dumps({"ok": True, "reason": "x"})]

    def respond(_call: FakeCall) -> Any:
        return outputs.pop(0)

    client = FakeLLMClient({"Verdict": respond})
    result = _generate(client)
    assert result.value == Verdict(ok=True, reason="x")
    assert len(result.usage) == 2
    assert "did not match the required schema" in client.calls[1].prompt


def test_output_still_invalid_after_repair_raises_with_usage() -> None:
    client = FakeLLMClient({"Verdict": lambda _c: {"ok": "maybe"}})
    with pytest.raises(LLMError) as raised:
        _generate(client)
    assert len(raised.value.usage) == 2  # spent tokens are still reported


def test_registry_defaults_to_fake_and_requires_keys_for_real_providers() -> None:
    assert get_llm_client(_settings()).provider == "fake"
    for provider in (LLMProvider.ANTHROPIC, LLMProvider.OPENAI, LLMProvider.MISTRAL):
        with pytest.raises(LLMConfigurationError, match="API_KEY is not set"):
            get_llm_client(_settings(llm_provider=provider, llm_model="m", llm_fast_model="f"))


def test_real_provider_requires_model_ids() -> None:
    with pytest.raises(LLMConfigurationError, match="LLM_MODEL"):
        get_llm_client(
            _settings(llm_provider=LLMProvider.ANTHROPIC, anthropic_api_key=SecretStr("k"))
        )


def _usage(provider: str, role: ModelRole, tokens_in: int, tokens_out: int) -> UsageRecord:
    return UsageRecord(
        node="n",
        provider=provider,
        model="m",
        role=role,
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        latency_ms=1,
    )


def test_cost_is_only_estimated_from_configured_prices() -> None:
    usage = [
        _usage("anthropic", ModelRole.MAIN, 1_000_000, 100_000),
        _usage("anthropic", ModelRole.FAST, 2_000_000, 0),
    ]
    assert estimate_cost_usd(_settings(), usage) is None  # no prices: no figure
    priced = _settings(
        llm_price_input_per_mtok=3.0,
        llm_price_output_per_mtok=15.0,
        llm_fast_price_input_per_mtok=1.0,
        llm_fast_price_output_per_mtok=5.0,
    )
    assert estimate_cost_usd(priced, usage) == pytest.approx(3.0 + 1.5 + 2.0)
    assert estimate_cost_usd(priced, [_usage("fake", ModelRole.MAIN, 10, 10)]) is None


def test_classification_schema_is_accepted_by_every_adapter() -> None:
    tool = tool_definition(RequestClassification)
    for module in (anthropic_client, openai_client, mistral_client):
        request = module.build_request(
            model="m", system="s", messages=MESSAGES, tool=tool, max_tokens=1
        )
        assert json.dumps(request)  # serializable as sent on the wire
