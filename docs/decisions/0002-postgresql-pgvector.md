# 0002 — PostgreSQL + pgvector as the single datastore
- Status: Accepted
- Date: 2026-11-30

## Context
We need relational data (equipment, incidents, approvals, audit), vector search, keyword
search, and durable agent checkpoints. Permission filtering must apply to retrieval.

## Decision
PostgreSQL 18 with pgvector (HNSW index) for dense retrieval, native full-text search
(`tsvector` + GIN) for keyword retrieval, and `langgraph-checkpoint-postgres` for agent
checkpoints — all in one database.

## Alternatives considered
- **Dedicated vector DB** (Qdrant, Weaviate, Pinecone): better at very large scale and
  richer ANN tuning, but a second datastore to secure and keep in sync, and permission
  filters would have to be duplicated outside SQL.
- **Elasticsearch/OpenSearch for BM25**: better ranking features than Postgres FTS, but a
  heavy JVM service for a corpus of hundreds of documents.
- **In-memory BM25 (rank-bm25)**: trivial, but not persistent, not filterable in SQL, and
  rebuilt on every start.

## Consequences
- + One backup, one security model; metadata and permission filters are plain `WHERE` clauses
  combined with vector search in one query.
- + Transactions span chunk writes and document status updates.
- − Postgres FTS ranking (`ts_rank_cd`) is weaker than true BM25; mitigated by hybrid fusion
  and reranking. Measured in the retrieval eval rather than assumed.
- − At millions of chunks, a dedicated vector engine may be warranted — documented as a scaling path.
