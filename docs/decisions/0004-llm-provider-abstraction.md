# 0004 — Own LLM provider interface over native SDKs
- Status: Accepted
- Date: 2026-11-30

## Context
Anthropic is the initial provider; OpenAI and Mistral must be swappable. Enterprises
switch providers for cost, data residency (e.g. EU hosting), or contract reasons. We also
need exact token accounting for cost estimates, and a fake provider for deterministic tests.

## Decision
Define a small application-level interface (`LLMClient` protocol): `generate_structured(
messages, schema)`, `generate_with_tools(messages, tools)`, `stream_text(messages)`, each
returning content plus normalized `Usage` (input/output tokens, model, latency). Implement
it with the **native SDKs** (`anthropic`, `openai`, `mistralai`) and a `FakeLLMClient`.
Model IDs come from environment variables per role (`LLM_MODEL`, `LLM_FAST_MODEL`); pricing
for cost estimation lives in a dated config table. Embeddings get a separate
`EmbeddingClient` interface because Anthropic has no embeddings endpoint.

### Implementation note (Phase 3)
Only `generate_structured` is implemented: each adapter forces a single tool whose input
schema is the Pydantic output model, and an invalid output gets one repair attempt.
Diagnostic analysis asks for extra read-only tools through a typed `tool_requests` field
of its structured output, which the graph executes itself; this keeps tool selection
inside the closed `ReadTool` list and works identically across the three providers.
`generate_with_tools` and `stream_text` were therefore not needed. Adapters are covered by
request/response mapping tests; live contract tests against real providers are not part of
the default suite.

## Alternatives considered
- **LangChain chat models** (`langchain-anthropic`, etc.): unified tool calling for free,
  but adds an abstraction layer we don't control, frequent breaking changes, and less
  direct access to provider features (prompt caching, usage fields). It remains a valid
  *implementation* behind our interface if an adapter becomes costly to maintain.
- **LiteLLM**: broad coverage, but a large dependency and proxy-oriented design for what is
  three adapters.
- **Direct SDK calls in nodes**: vendor lock-in and untestable nodes.

## Consequences
- + Nodes depend on our interface only; switching provider is configuration.
- + Accurate usage/cost accounting at one place.
- − We maintain three adapters, including provider differences in structured output and
  tool-call formats. Covered by adapter mapping tests; a live contract suite is future work.
- − Output quality is not provider-independent: the eval suite must be re-run per provider.
