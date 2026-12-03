"""Build the configured LLM client and estimate cost from configured prices."""

from collections.abc import Iterable, Mapping
from typing import Protocol, TypedDict

from pydantic import SecretStr

from fieldops.ai.providers.base import LLMClient, LLMConfigurationError, ModelRole
from fieldops.ai.providers.fake import FakeLLMClient, Responder
from fieldops.core.config import LLMProvider, Settings


def _key(value: SecretStr | None, name: str) -> str:
    if value is None or not value.get_secret_value():
        raise LLMConfigurationError(f"{name} is not set.")
    return value.get_secret_value()


class _Common(TypedDict):
    model: str
    fast_model: str
    timeout: float
    max_tokens: int


def get_llm_client(
    settings: Settings, fake_responders: Mapping[str, Responder] | None = None
) -> LLMClient:
    common = _Common(
        model=settings.llm_model,
        fast_model=settings.llm_fast_model,
        timeout=settings.llm_timeout_seconds,
        max_tokens=settings.llm_max_output_tokens,
    )
    match settings.llm_provider:
        case LLMProvider.ANTHROPIC:
            from fieldops.ai.providers.anthropic_client import AnthropicClient

            return AnthropicClient(
                api_key=_key(settings.anthropic_api_key, "ANTHROPIC_API_KEY"), **common
            )
        case LLMProvider.OPENAI:
            from fieldops.ai.providers.openai_client import OpenAIClient

            return OpenAIClient(api_key=_key(settings.openai_api_key, "OPENAI_API_KEY"), **common)
        case LLMProvider.MISTRAL:
            from fieldops.ai.providers.mistral_client import MistralClient

            return MistralClient(
                api_key=_key(settings.mistral_api_key, "MISTRAL_API_KEY"), **common
            )
        case LLMProvider.FAKE:
            if fake_responders is None:
                from fieldops.ai.agent.fake_policy import DEMO_RESPONDERS

                fake_responders = DEMO_RESPONDERS
            return FakeLLMClient(fake_responders)


class UsageLike(Protocol):
    @property
    def provider(self) -> str: ...

    @property
    def role(self) -> ModelRole: ...

    @property
    def input_tokens(self) -> int: ...

    @property
    def output_tokens(self) -> int: ...


def estimate_cost_usd(settings: Settings, usages: Iterable[UsageLike]) -> float | None:
    """None unless prices are configured for every role used: no invented figures.

    Fake-provider usage is never priced; a run that used only the fake provider has no cost.
    """
    prices = {
        ModelRole.MAIN: (settings.llm_price_input_per_mtok, settings.llm_price_output_per_mtok),
        ModelRole.FAST: (
            settings.llm_fast_price_input_per_mtok,
            settings.llm_fast_price_output_per_mtok,
        ),
    }
    total = 0.0
    priced = False
    for usage in usages:
        if usage.provider == "fake":
            continue
        priced = True
        price_in, price_out = prices[usage.role]
        if price_in is None or price_out is None:
            return None
        total += (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000
    return round(total, 6) if priced else None
