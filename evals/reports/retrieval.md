# Retrieval evaluation

Generated 2026-12-03T12:51:19+00:00 at commit `5b39a87` by `python -m fieldops.evaluation.retrieval`. Synthetic corpus, hand-written gold labels (36 queries). Latencies measured on the machine that ran the evaluation (CPU, local models); they are indicative only.

Embedding: `BAAI/bge-small-en-v1.5` (local). Reranker: `Xenova/ms-marco-MiniLM-L-6-v2`. Chunks <= 350 words, overlap 50. 30 candidates per retriever, RRF k=60.

| Mode | Hit@1 | Hit@5 | Recall@5 | Precision@5 | MRR@10 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|
| dense | 0.75 | 0.94 | 0.86 | 0.26 | 0.82 | 24 | 34 |
| keyword | 0.61 | 0.92 | 0.85 | 0.25 | 0.73 | 15 | 20 |
| hybrid | 0.69 | 0.94 | 0.88 | 0.26 | 0.80 | 31 | 38 |
| hybrid_rerank | 0.92 | 0.97 | 0.94 | 0.29 | 0.94 | 620 | 678 |

Queries without a relevant hit in the top 5:

- dense: q33, q35
- keyword: q03, q21, q23
- hybrid: q18, q23
- hybrid_rerank: q35

Permission check (restricted targets returned to an INTERNAL-clearance user): none.

Precision@k is bounded by the number of relevant chunks per query (often 1-3), so it cannot reach 1.0; compare it between modes, not against 1.
