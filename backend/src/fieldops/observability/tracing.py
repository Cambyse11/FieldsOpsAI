"""OpenTelemetry tracing (ADR-0008).

Off by default. When `OTEL_EXPORTER_OTLP_ENDPOINT` and/or the `LANGFUSE_*` keys are set,
spans are exported over OTLP/HTTP:

- HTTP requests (FastAPI instrumentation, health probes excluded);
- `agent.run` per execution segment, `agent.node <name>` per graph node,
  `agent.tool <name>` per tool call, and `gen_ai.generate` per model call carrying the
  GenAI semantic-convention attributes (system, model, token usage).

Langfuse ingests OTLP natively (`/api/public/otel`), so it is just a second exporter; no
Langfuse SDK runs in the process.

Guarantees:
- **fail-open**: export happens in a background batch processor with a short timeout; an
  unreachable collector loses spans, never a request;
- **no content by default**: prompts, evidence and model outputs are attached only when
  `OTEL_CAPTURE_CONTENT=true`. Span attributes are identifiers, sizes, timings and outcomes;
  the user is identified by id, never by e-mail.
"""

import base64
import functools
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Any, Final

import structlog
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, Status, StatusCode, Tracer

from fieldops.core.config import Settings

logger = structlog.get_logger(__name__)

TRACER_NAME: Final = "fieldops"
EXPORT_TIMEOUT_SECONDS: Final = 5
MAX_CONTENT_CHARS: Final = 4000

_provider: TracerProvider | None = None
_capture_content = False


def _traces_url(base: str, path: str) -> str:
    return base.rstrip("/") + path


def export_targets(settings: Settings) -> list[tuple[str, str, dict[str, str]]]:
    """(name, traces URL, headers) for each configured backend."""
    targets: list[tuple[str, str, dict[str, str]]] = []
    if settings.otel_exporter_otlp_endpoint:
        targets.append(
            ("otlp", _traces_url(settings.otel_exporter_otlp_endpoint, "/v1/traces"), {})
        )
    if settings.langfuse_host and settings.langfuse_public_key and settings.langfuse_secret_key:
        credentials = (
            f"{settings.langfuse_public_key}:{settings.langfuse_secret_key.get_secret_value()}"
        )
        token = base64.b64encode(credentials.encode()).decode()
        targets.append(
            (
                "langfuse",
                _traces_url(settings.langfuse_host, "/api/public/otel/v1/traces"),
                {"Authorization": f"Basic {token}"},
            )
        )
    return targets


def configure_tracing(settings: Settings) -> bool:
    """Install the exporting tracer provider once per process; False when tracing is off."""
    global _provider, _capture_content
    if _provider is not None:
        return True
    targets = export_targets(settings)
    if not targets:
        return False
    provider = TracerProvider(
        resource=Resource.create(
            {
                "service.name": settings.otel_service_name,
                "deployment.environment.name": settings.environment.value,
            }
        )
    )
    for _, url, headers in targets:
        exporter = OTLPSpanExporter(endpoint=url, headers=headers, timeout=EXPORT_TIMEOUT_SECONDS)
        provider.add_span_processor(BatchSpanProcessor(exporter))
    _provider = provider
    _capture_content = settings.otel_capture_content
    logger.info("tracing_enabled", exporters=[name for name, _, _ in targets])
    return True


def use_provider(provider: TracerProvider | None, *, capture_content: bool = False) -> None:
    """Swap the provider (tests use an in-memory exporter)."""
    global _provider, _capture_content
    _provider = provider
    _capture_content = capture_content


def shutdown() -> None:
    if _provider is not None:
        _provider.shutdown()


def provider() -> TracerProvider | None:
    return _provider


def tracer() -> Tracer:
    if _provider is not None:
        return _provider.get_tracer(TRACER_NAME)
    return trace.get_tracer(TRACER_NAME)  # no-op unless the host process configured one


def capture_content() -> bool:
    return _capture_content


def content(text: str) -> str:
    return text[:MAX_CONTENT_CHARS]


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Span]:
    """A span that records exceptions and marks itself as an error when one escapes."""
    with tracer().start_as_current_span(
        name,
        attributes={k: v for k, v in attributes.items() if v is not None},
        record_exception=True,
        set_status_on_exception=True,
    ) as current:
        yield current


def mark_error(current: Span, message: str) -> None:
    current.set_status(Status(StatusCode.ERROR, message[:200]))


def traced_node[**P, R](name: str, fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Wrap a graph node in an `agent.node` span (the signature is preserved for LangGraph)."""

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        with span(f"agent.node {name}", **{"fieldops.agent.node": name}) as current:
            result = await fn(*args, **kwargs)
            if isinstance(result, dict) and result.get("errors"):
                current.set_attribute("fieldops.agent.errors", len(result["errors"]))
            return result

    return wrapper
