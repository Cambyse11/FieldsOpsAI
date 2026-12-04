"""Tracing: spans for every node, tool and model call; no content unless enabled."""

from collections.abc import Iterator

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from fieldops.core.config import Settings
from fieldops.observability import tracing
from tests.integration.test_agent_graph import SCENARIO, _run, harness

pytestmark = pytest.mark.usefixtures("seeded_database")


@pytest.fixture
def exporter() -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracing.use_provider(provider)
    yield exporter
    tracing.use_provider(None)


def test_agent_run_emits_node_tool_and_model_spans(
    settings: Settings, exporter: InMemorySpanExporter
) -> None:
    _run(harness(settings).start(f"{SCENARIO} stopped reporting since this morning"))
    spans = exporter.get_finished_spans()
    names = {s.name for s in spans}
    assert {"agent.node classify", "agent.node analyze", "agent.node final_report"} <= names
    assert "agent.tool get_equipment" in names
    generations = [s for s in spans if s.name == "gen_ai.generate"]
    assert generations
    attributes = generations[0].attributes or {}
    assert attributes["gen_ai.system"] == "fake"
    tokens = attributes["gen_ai.usage.input_tokens"]
    assert isinstance(tokens, int)
    assert tokens > 0
    # Tool spans are children of node spans: one trace per run.
    tool = next(s for s in spans if s.name == "agent.tool get_equipment")
    parent = next(s for s in spans if tool.parent and s.context.span_id == tool.parent.span_id)
    assert parent.name.startswith("agent.node")
    # No prompt, evidence or output text by default.
    for span in spans:
        for key in span.attributes or {}:
            assert not key.startswith("langfuse.observation."), key


def test_content_is_exported_only_when_enabled(
    settings: Settings, exporter: InMemorySpanExporter
) -> None:
    tracing.use_provider(tracing.provider(), capture_content=True)
    _run(harness(settings).start("What is the procedure to replace a logger SD card?"))
    generation = next(s for s in exporter.get_finished_spans() if s.name == "gen_ai.generate")
    assert "SD card" in str((generation.attributes or {})["langfuse.observation.input"])


def test_tracing_is_off_without_exporters(settings: Settings) -> None:
    assert tracing.configure_tracing(settings) is False
    assert tracing.provider() is None


def test_exporters_for_otlp_and_langfuse() -> None:
    settings = Settings(
        otel_exporter_otlp_endpoint="http://127.0.0.1:4318/",
        langfuse_host="https://langfuse.example",
        langfuse_public_key="pk-test",
        langfuse_secret_key="sk-test",
    )
    targets = {name: (url, headers) for name, url, headers in tracing.export_targets(settings)}
    assert targets["otlp"] == ("http://127.0.0.1:4318/v1/traces", {})
    url, headers = targets["langfuse"]
    assert url == "https://langfuse.example/api/public/otel/v1/traces"
    assert headers["Authorization"].startswith("Basic ")
