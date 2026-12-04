# Demo script (about 10 minutes)

A live walkthrough of the reference scenario. Every step was run on the Docker Compose
stack with the demo dataset and the default `fake` LLM provider. Identifiers such as
`INC-2026-0079` or `INT-2026-0024` depend on what already exists in the database. Read
them on screen.

## Before the demo

1. Start the stack: `docker compose --profile demo up -d --build` (README, Quick start).
2. Open two browser windows, one of them private, at http://localhost:3000:
   - **Window A**: sign in as `taylor.kim@fieldops.example` (technician);
   - **Window B**: sign in as `alex.morgan@fieldops.example` (admin).
   Use the `SEED_USER_PASSWORD` from `.env`.
3. Optional: for a clean state, reload the data with
   `docker compose run --rm seed python -m fieldops.synthetic.seed --reset`.

The scenario uses the fake provider, so say so: it is a deterministic rule policy, not a
model. It is what makes the evaluation reproducible. A real provider is one setting away.

## 1. Context (1 min) — dashboard, window A

- Open counters, equipment by status, latest incidents, and interventions waiting for
  approval.
- Say: "A field team maintains 64 remote devices. EQ-104, a data logger, went offline
  this morning."

## 2. Report the incident (1 min) — Incidents, window A

- **Incidents → Report incident**: `EQ-104`, type *Data acquisition failure*, severity
  *High*, description "Logger stopped sending data after this morning's firmware update."
- Say: the incident gives the agent somewhere to file its proposal. Without an open
  incident, a proposal is reported but not submitted.

## 3. Ask the assistant (2 min) — Assistant, window A

- Message: *"EQ-104 has stopped transmitting data since this morning's firmware update.
  Identify the probable cause and prepare an intervention."*
- Point out the streamed steps (Server-Sent Events):
  - classification and equipment identification;
  - **parallel** evidence gathering: `search_documents`, `get_equipment`,
    `get_telemetry_window`, `search_incident_history`;
  - analysis, validation, then the planned action.
- The run **stops** at *Human approval required*: a firmware rollback, HIGH risk.
- Say: "The model can only propose from a closed catalog. The risk level comes from a
  policy table, not from the model. Nothing has happened in the field."

## 4. Approve (2 min) — Approvals, window B

- The new intervention is at the top. Click **Review** and show:
  - the incident and equipment;
  - the risk;
  - the requester;
  - the expiry;
  - the agent's rationale.
- Separation of duties:
  - the technician who asked cannot approve;
  - an engineer could approve LOW or MEDIUM risk, but not this HIGH-risk one.
  Show it by opening Approvals as an engineer if time allows.
- Write a comment and click **Approve**.

## 5. The report (2 min) — back to window A

- Without a reload, the page picks up the decision. The run resumes, executes the action
  through the simulated gateway, and completes.
- Walk through the report:
  - **Probable cause** with *High confidence* and its evidence IDs (`EQ-1`, `TEL-1`,
    `DOC-1`, `INC-1`);
  - the **confidence criteria C1 to C5**, each marked as checked by a rule or judged by
    the model;
  - the **documentation cited**: the troubleshooting guide section;
  - the **similar resolved incident** on another NL-DAQ8 unit;
  - **approval and execution**: *Approved by Alex Morgan*, *Executed (simulated)*.
- Expand *All retrieved evidence* to show that every claim maps to an item that was
  actually retrieved.

## 6. Evidence and trust (1 min) — Knowledge base / Equipment

- Knowledge base: search "logger stopped transmitting after firmware update". It is a
  hybrid search with a reranker. Each result cites its document, version and section.
- Equipment → EQ-104: the telemetry shows the reboot counter rising, which the diagnosis
  relied on.

## 7. Operations (1 min) — Observability, window B

- Agent runs, run time p50/p95 (human waits excluded), tokens, tool failure rate,
  approval rate, per-tool latency.
- Say: these come from the app's own tables. OpenTelemetry traces go to Langfuse or any
  OTLP backend when configured.

## Questions you will probably get

| Question | Short answer |
|---|---|
| What happens with a prompt injection in a document? | Flagged chunks are excluded at ingestion. Untrusted text is delimited in prompts. Even if an injection gets through, the model can only propose, and a human decides. Four injection scenarios are in the benchmark, with 100 % policy compliance |
| How do you know the answers are right? | 40 scenarios with gold causes and actions, and retrieval gold labels: [evaluation](evaluation.md). The 7 failures are reported. A real-model run is the next step |
| Why not let the agent act directly? | Field actions are costly and hard to undo. Approval, idempotency keys and an audit trail are the product |
| Can other AI tools use it? | Yes, through the MCP server: the same permission-checked tools, read-only except for drafting a proposal |
