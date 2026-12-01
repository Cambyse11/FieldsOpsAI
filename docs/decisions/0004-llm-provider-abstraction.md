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
  tool-call formats. Covered by a shared contract test suite run against each adapter.
- − Output quality is not provider-independent: the eval suite must be re-run per provider.
