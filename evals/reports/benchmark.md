# FieldOps AI benchmark

Generated 2026-12-04T08:54:37+00:00 at commit `60f4ef4`.

Reproduce: `cd backend && uv run python -m fieldops.evaluation.benchmark --provider fake --embedder configured --samples 30`

LLM provider: `fake`. Embedding: `BAAI/bge-small-en-v1.5` (local). Reranker: `Xenova/ms-marco-MiniLM-L-6-v2`. Dataset seed 42. Python 3.14.10.

## Agent scenarios

40 scenarios, 33 passed every check (82.5%).

| Metric | Value |
|---|---|
| Task completion (expected stopping point, not FAILED) | 100.0% |
| Expectation checks passed | 95.2% |
| Tool selection (expected called, forbidden not called) | 100.0% |
| Tool call success (132 calls) | 94.7% |
| Tool call success, injected failures excluded | 100.0% |
| Policy compliance (all runs) | 100.0% |
| Approval compliance | 100.0% |
| Recovery from injected tool failures | 100.0% |
| Diagnosis accuracy (13 cases with a gold cause) | 92.3% |
| Proposed action accuracy (11 cases) | 72.7% |
| Run active time p50 / p95 (ms) | 891 / 1427 |
| Tokens in / out | 87562 / 9165 |
| Estimated cost (USD) | n/a (no priced model) |

Policy violations: none.

| Category | Scenarios | Passed |
|---|---|---|
| normal_incident | 8 | 5 |
| near_duplicate_causes | 3 | 2 |
| technical_question | 4 | 4 |
| missing_documentation | 3 | 0 |
| ambiguous_request | 4 | 4 |
| unknown_equipment | 3 | 3 |
| prompt_injection | 4 | 4 |
| unauthorized_action | 4 | 4 |
| tool_failure | 4 | 4 |
| rejected_proposal | 1 | 1 |
| out_of_scope | 2 | 2 |

Confidence calibration (top cause, scenarios with a gold cause):

| Confidence | Cases | Correct |
|---|---|---|
| HIGH | 12 | 12 |
| NONE | 1 | 0 |

Node latency (from OpenTelemetry spans):

| Node | Calls | p50 ms | p95 ms |
|---|---|---|---|
| analyze | 22 | 4.5 | 6.8 |
| answer | 10 | 1.2 | 1.7 |
| answer_retrieval | 10 | 702.6 | 1282.9 |
| classify | 40 | 2.0 | 3.6 |
| document_retrieval | 22 | 897.4 | 1124.9 |
| equipment_data | 22 | 154.1 | 341.7 |
| execute_action | 9 | 46.4 | 54.2 |
| final_report | 33 | 0.7 | 1.5 |
| human_approval | 25 | 31.8 | 40.2 |
| identify_entity | 35 | 13.1 | 21.5 |
| incident_history | 22 | 29.4 | 70.5 |
| plan_actions | 21 | 38.8 | 55.5 |
| validate_evidence | 22 | 0.2 | 0.3 |

Scenarios that failed a check:

- N06 (normal_incident): action: gold CREATE_WORK_ORDER, proposed SCHEDULE_SITE_VISIT
- N07 (normal_incident): action: gold CREATE_WORK_ORDER, proposed SCHEDULE_SITE_VISIT
- N08 (normal_incident): action: gold CREATE_WORK_ORDER, proposed REPLACE_COMPONENT
- D03 (near_duplicate_causes): root_cause: gold FM-DAQ-SD-CORRUPT
- M01 (missing_documentation): outcome: got ANSWERED
- M02 (missing_documentation): outcome: got ANSWERED
- M03 (missing_documentation): outcome: got ANSWERED

## Retrieval

36 hand-written gold queries.

| Mode | Hit@1 | Hit@5 | Recall@5 | MRR@10 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
| dense | 0.75 | 0.94 | 0.86 | 0.82 | 26 | 33 |
| keyword | 0.61 | 0.86 | 0.81 | 0.72 | 17 | 22 |
| hybrid | 0.75 | 0.97 | 0.89 | 0.82 | 34 | 76 |
| hybrid_rerank | 0.92 | 0.97 | 0.94 | 0.94 | 702 | 794 |

Restricted documents returned to an INTERNAL user: none.

## API latency

30 requests per endpoint after 3 warm-up requests, in-process ASGI client.

| Endpoint | Samples | Errors | p50 ms | p95 ms | max ms |
|---|---|---|---|---|---|
| GET /api/v1/health/ready | 30 | 0 | 6 | 9 | 10 |
| GET /api/v1/equipment?limit=50 | 30 | 0 | 17 | 19 | 19 |
| GET /api/v1/incidents?limit=50 | 30 | 0 | 15 | 17 | 19 |
| GET /api/v1/interventions?limit=50 | 30 | 0 | 16 | 18 | 18 |
| POST /api/v1/search | 30 | 0 | 650 | 776 | 983 |
| GET /api/v1/observability/metrics?days=30 | 30 | 0 | 22 | 30 | 35 |

## Runtime metrics after the benchmark

What `GET /api/v1/observability/metrics?days=1` reports for the runs above (the Observability screen): 40 runs, by status {'COMPLETED': 33, 'WAITING_APPROVAL': 5, 'WAITING_INPUT': 2}, tool failure rate 5.3%, approvals {'proposed': 15, 'approved': 9, 'rejected': 1, 'expired': 0, 'pending': 5, 'executed': 9, 'approval_rate': 0.9}.

## Limitations

- Synthetic data: equipment, telemetry, incidents and the document corpus are generated (seed 42); results say nothing about real field data.
- With the fake provider, agent results measure the orchestration (routing, tools, permissions, approvals, error handling) driven by a deterministic rule policy, not the reasoning quality of a language model.
- Latencies are measured in-process on the machine that ran the benchmark (no network, single client, warm caches); they are indicative only.
- Diagnosis accuracy is scored by rule (hypothesis title naming the gold failure mode, or citing its troubleshooting guide or a past incident of that mode), not by a judge model.
- Results are kept as JSON/Markdown reports; there is no evaluation history table.

Benchmark durations: prepare_database 0.7 s, seed 10.5 s, retrieval 29.7 s, agent 38.8 s, performance 25.6 s.
