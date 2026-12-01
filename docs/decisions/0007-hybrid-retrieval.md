# 0007 — Hybrid retrieval with local embeddings by default
- Status: Accepted
- Date: 2026-11-30

## Context
Technical documentation mixes natural language ("loss of communication after power
cycle") with exact identifiers (error codes `E-217`, model codes, firmware versions).
Dense embeddings handle paraphrase but blur exact tokens; keyword search does the reverse.
The demo must also run without paid API keys.

## Decision
- Dense retrieval (pgvector cosine, HNSW) + keyword retrieval (Postgres FTS), merged with
  **Reciprocal Rank Fusion** (rank-based, so no score normalization between incomparable
  scales), then a **cross-encoder reranker** on the top ~30 candidates.
- Metadata and permission filters applied in SQL before ranking.
- Default embedding and reranking models run **locally via FastEmbed (ONNX, no PyTorch)**;
  API embeddings (OpenAI, Mistral) are selectable by configuration.
- Structure-aware chunking (respect headings/pages, ~500 tokens, overlap), every chunk keeps
  document/version/page/section for citation.

## Alternatives considered
- **Dense only**: simpler; fails on error codes and part numbers — exactly what technicians type.
- **Weighted score fusion**: requires normalizing cosine and `ts_rank` scores; fragile.
- **LLM reranking**: strong but adds latency and cost to every query.
- **PyTorch sentence-transformers**: more model choice, but multi-GB images.

## Consequences
- + Demo works offline for retrieval; costs only on generation.
- + Each stage measurable separately (dense vs keyword vs hybrid vs reranked) in the eval.
- − Local models download at first start (cached in a volume); CPU latency to be measured.
- − Changing embedding model requires re-embedding (see data model notes).
