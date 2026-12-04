# Video script (about 4 minutes)

Screen recording of the [demo script](demo-script.md) with a voice-over. The timings are
targets. Record at 1440×900, the size of the README screenshots.

| Time | On screen | Voice-over |
|---|---|---|
| 0:00–0:20 | README title, then the dashboard | "When a remote data logger stops reporting, a technician has to piece together manuals, telemetry and past incidents before sending anyone on site. FieldOps AI is an assistant built for that job, with one rule: no action without evidence and without a human decision." |
| 0:20–0:45 | Architecture diagram from the README | "Under the hood: a FastAPI backend with a LangGraph agent, PostgreSQL with pgvector for records, vectors and agent checkpoints, and a Next.js front end. The agent and an MCP server share one tool registry, so permissions are checked in one place." |
| 0:45–1:30 | Assistant: the EQ-104 request, steps streaming | "A technician describes the problem. The agent identifies EQ-104, then gathers evidence in parallel: the documentation through hybrid search, the equipment's telemetry, and similar resolved incidents. The model never writes SQL: it calls typed tools, each permission-checked and audited." |
| 1:30–1:50 | Run paused: *Human approval required* | "It proposes a firmware rollback, and stops. The risk level comes from a policy table. Nothing has been executed." |
| 1:50–2:30 | Window B: approval center, Review dialog, Approve | "An administrator reviews the rationale. The requester can't approve their own request, and an engineer couldn't approve a high-risk action. The decision is recorded with a comment." |
| 2:30–3:15 | Window A: the report appears; scroll through causes, criteria, citations, execution | "The run resumes on its own and completes. Each probable cause cites its evidence, and the confidence isn't the model's opinion: it's a rubric checked by code. Execution is idempotent and simulated in this demo." |
| 3:15–3:40 | Observability page, then `evals/reports/benchmark.md` | "Every run is measured: latency without the human wait, tokens, tool failures, approvals. And a reproducible benchmark covers 40 scenarios, including prompt injection and unauthorized actions, with 100 % policy compliance. Those agent numbers use a deterministic fake model; a real-model run is next." |
| 3:40–4:00 | README "Quick start" | "Everything runs with one Docker Compose command on synthetic data. The design decisions, the security review and the load test are all in the repository." |

Recording notes:

- Say on camera that the model is the fake provider, as the voice-over does at 3:15.
- Reload the demo data before recording: `docker compose run --rm seed python -m
  fieldops.synthetic.seed --reset`.
- Do not show `.env` or a terminal with secrets in it.
