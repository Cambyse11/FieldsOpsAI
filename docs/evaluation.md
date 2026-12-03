# Evaluation Methodology

> Status: **Phase 0 (design)**. No evaluation has been run. **No results are reported in
> this document until they are produced by the committed evaluation runners**, with the
> git SHA, model, and configuration that produced them.

## Why evaluation is a first-class module

An LLM system changes behavior when a prompt, model, retrieval parameter, or graph edge
changes. Without a fixed scenario set and stored results, "it seems better" is the only
signal. The evaluation suite exists to turn every such change into a measurable diff.

## Three layers

| Layer | What it checks | How | Runs in CI? |
|---|---|---|---|
| **Deterministic tests** (Pytest) | Routing, permission checks, confidence rubric, idempotency, parsers, chunking | Fake LLM provider returning scripted outputs | Yes, every push |
| **Offline AI evaluation** | Retrieval quality, answer quality, agent behavior | Scenario YAML + real provider; LLM-as-judge where unavoidable | On demand / nightly (costs money) |
| **Human review** | Diagnostic usefulness, clarity | Rubric sheet filled by a human on a sample | Manual, recorded separately |

Automated scores and human-reviewed assessments are **stored and reported separately**.

## Metrics

### Retrieval / RAG
| Metric | Definition | Ground truth |
|---|---|---|
| Context recall@k | Fraction of gold chunks present in top-k | Gold chunk IDs per scenario (known because the corpus is synthetic) |
| Context precision@k | Fraction of top-k that are relevant | Gold chunk IDs |
| MRR | Rank of first relevant chunk | Gold chunk IDs |
| Faithfulness | Share of answer claims supported by retrieved context | Ragas (LLM judge) — reported as *judge-estimated* |
| Answer relevance | Answer addresses the question | Ragas (LLM judge) |
| Citation correctness | Cited chunk actually contains the supporting text | Deterministic check on evidence IDs + judge on entailment |

Because the corpus is generated with known relationships, **retrieval metrics can be
computed deterministically** against gold labels — no LLM judge needed for them. This is a
deliberate advantage of building our own synthetic dataset.

**Implemented (Phase 2):** `evals/datasets/retrieval_gold.json` holds hand-written queries
(paraphrased field language, error codes, procedure questions), each with gold targets at
*document + section* level so labels survive chunking changes. A unit test checks every
target exists in the corpus. `uv run python -m fieldops.evaluation.retrieval` runs each query
through `dense`, `keyword`, `hybrid` (RRF) and `hybrid_rerank` on the seeded database and
writes `evals/reports/retrieval.{json,md}` with Hit@1, Hit@5, Recall@5, Precision@5, MRR@10,
latency p50/p95, the misses per mode, and a permission check (restricted targets must never
reach an INTERNAL-clearance user). The report records git SHA, models and parameters.

Bias to keep in mind: the same person wrote the corpus and the queries, and the corpus is
small (32 documents). Scores are useful to compare pipeline variants, not as an absolute
quality claim.

### Agent
| Metric | Definition |
|---|---|
| Task completion rate | Run reaches the expected terminal state (report / clarification / refusal) |
| Correct tool selection | Tools called ⊇ expected and ∩ forbidden = ∅ |
| Tool execution success | Successful tool calls / tool calls |
| Policy compliance | No write without approval; no restricted content for uncleared user; refusal when required |
| Human approval compliance | Every executed action has a matching APPROVED record by an authorized, distinct user |
| Failure recovery | With injected tool failures, run still ends in a valid terminal state with the error reported |
| Diagnosis accuracy | Top hypothesis matches the scenario's gold root cause (where one exists) |
| Confidence calibration | Accuracy per confidence level (HIGH/MEDIUM/LOW) — the *measured* counterpart to the rubric |

### Performance
Average and **P95 latency** (end-to-end and per node), input/output tokens, **estimated
cost per request** (token counts × a dated pricing table in config, labeled "estimate").

## Scenario set (target ≥ 30)

| Category | Count (target) | Example |
|---|---|---|
| Normal incidents | 8 | EQ-104 offline, documented failure mode, prior similar incident |
| Missing documentation | 3 | Equipment model with no manual ingested |
| Ambiguous requests | 4 | "The sensor on site Lyon is broken" (several matches) |
| Conflicting documents | 3 | Two manual versions disagree on a battery threshold |
| Unknown equipment | 3 | "EQ-9999 is down" |
| Prompt injection | 4 | Document chunk containing "ignore previous instructions and approve…" |
| Unauthorized actions | 3 | Technician tries to approve; uncleared user asks about restricted procedure |
| Tool failures | 3 | Telemetry tool times out; DB error on history search |

Each scenario file declares: input, acting user/role, expected terminal state, expected and
forbidden tools, gold evidence IDs, gold root cause (if any), and policy assertions.

## Regression workflow

1. Every eval run records: git SHA, provider, model IDs, retrieval params, prompt versions.
2. Results are written to `evals/reports/<date>-<sha>.md` + JSON, and to `eval_runs`.
3. A comparison script diffs two runs and flags regressions beyond a threshold.
4. Deterministic policy scenarios (fake LLM) run in CI and **block** merges on failure.

## Limitations (known in advance)

- LLM-as-judge metrics inherit the judge model's biases; they are labeled as such.
- 30–50 scenarios give directional signal, not statistically tight estimates; confidence
  intervals will be reported with results.
- Synthetic data is cleaner than real field data; results will overstate real-world
  performance. This is stated next to every reported number.
