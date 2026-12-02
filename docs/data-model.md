# Data Model

> Status: **Phase 0 (design)**. Tables are created by Alembic migrations in Phase 1
> (core), Phase 2 (RAG) and Phase 3 (agent). Field lists are indicative; the migrations
> are the source of truth once they exist.

## Design principles

- **UUID primary keys** internally; **human-readable business keys** where operators use
  them (`EQ-104`, `INC-2025-0042`, `INT-2025-0007`), unique-indexed.
- **Timestamps in UTC** (`timestamptz`), `created_at` / `updated_at` on every table.
- **Enums as PostgreSQL enums** for small, stable sets (role, status, severity); JSONB only
  for genuinely open-ended metadata — never for fields we filter on.
- **Soft delete / archive** for documents and users (audit needs history); hard delete
  nowhere in normal flows.
- **Audit log is append-only** (no UPDATE/DELETE grants for the application role — Phase 7).

## Entity relationship diagram

```mermaid
erDiagram
    USERS ||--o{ REFRESH_TOKENS : has
    USERS ||--o{ API_TOKENS : "has (MCP)"
    SITES ||--o{ EQUIPMENT : hosts
    EQUIPMENT ||--o{ EQUIPMENT : "powers / relays data for"
    EQUIPMENT_MODELS ||--o{ EQUIPMENT : "instance of"
    EQUIPMENT ||--o{ TELEMETRY_READINGS : emits
    EQUIPMENT ||--o{ INCIDENTS : "affected by"
    INCIDENTS ||--o{ INTERVENTIONS : "resolved by"
    EQUIPMENT ||--o{ INTERVENTIONS : "target of"
    INTERVENTIONS ||--o{ APPROVALS : "decided by"
    USERS ||--o{ APPROVALS : decides
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : "has versions"
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : "split into"
    DOCUMENTS }o--o{ EQUIPMENT_MODELS : "applies to"
    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ AGENT_RUNS : contains
    AGENT_RUNS ||--o{ AGENT_STEPS : records
    AGENT_RUNS ||--o{ INTERVENTIONS : proposes
    USERS ||--o{ AUDIT_LOGS : "actor of"
    EVAL_RUNS ||--o{ EVAL_RESULTS : contains

    USERS {
        uuid id PK
        string email UK
        string full_name
        string password_hash "argon2id"
        enum role "ADMIN | ENGINEER | TECHNICIAN"
        enum clearance "INTERNAL | RESTRICTED"
        bool is_active
    }
    SITES {
        uuid id PK
        string code UK
        string name
        string region
    }
    EQUIPMENT_MODELS {
        uuid id PK
        string manufacturer
        string model_code UK
        enum category "SENSOR | DAQ | POWER | COMMS | ENVIRONMENTAL"
    }
    EQUIPMENT {
        uuid id PK
        string tag UK "EQ-104"
        uuid model_id FK
        uuid site_id FK
        enum status "OPERATIONAL | DEGRADED | OFFLINE | MAINTENANCE | DECOMMISSIONED"
        string firmware_version
        timestamptz firmware_updated_at
        timestamptz installed_at
        timestamptz last_seen_at
        uuid powered_by_id FK "nullable, POWER device"
        uuid connected_via_id FK "nullable, DAQ or COMMS device"
        jsonb attributes
    }
    TELEMETRY_READINGS {
        bigint id PK
        uuid equipment_id FK
        timestamptz recorded_at
        string metric "battery_v, rssi_dbm, temp_c ..."
        float value
    }
    INCIDENTS {
        uuid id PK
        string reference UK
        uuid equipment_id FK
        enum type "COMMUNICATION | BATTERY | SENSOR | ABNORMAL_MEASUREMENT | POWER | DAQ"
        enum severity "LOW | MEDIUM | HIGH | CRITICAL"
        enum status "OPEN | INVESTIGATING | RESOLVED | CLOSED"
        text description
        text root_cause "confirmed, nullable"
        text resolution
        uuid reported_by FK
        timestamptz opened_at
        timestamptz resolved_at
    }
    INTERVENTIONS {
        uuid id PK
        string reference UK
        uuid incident_id FK
        uuid equipment_id FK
        uuid agent_run_id FK "nullable"
        enum action_type "closed catalog"
        enum risk_level "LOW | MEDIUM | HIGH"
        enum status "DRAFT | PENDING_APPROVAL | APPROVED | REJECTED | EXPIRED | EXECUTING | EXECUTED | FAILED"
        jsonb proposal "actions, rationale, evidence_ids"
        string idempotency_key UK
        uuid requested_by FK
        jsonb execution_result
    }
    APPROVALS {
        uuid id PK
        uuid intervention_id FK
        uuid decided_by FK
        enum decision "APPROVED | REJECTED"
        text comment
        timestamptz decided_at
    }
    DOCUMENTS {
        uuid id PK
        string title
        enum doc_type "MANUAL | PROCEDURE | TROUBLESHOOTING | BULLETIN"
        enum classification "INTERNAL | RESTRICTED"
        uuid active_version_id FK
        bool archived
    }
    DOCUMENT_VERSIONS {
        uuid id PK
        uuid document_id FK
        int version_number
        string filename
        string mime_type
        string sha256
        enum ingestion_status "PENDING | PROCESSING | READY | FAILED"
        text ingestion_error
        uuid uploaded_by FK
    }
    DOCUMENT_CHUNKS {
        uuid id PK
        uuid document_version_id FK
        int chunk_index
        int page_number "nullable"
        string section
        text content
        vector embedding "dimension from config"
        tsvector content_tsv "generated column"
        string embedding_model
        jsonb metadata "failure_modes, model_codes, injection_flag"
    }
    CONVERSATIONS {
        uuid id PK
        uuid user_id FK
        string title
    }
    AGENT_RUNS {
        uuid id PK
        uuid conversation_id FK
        string thread_id "LangGraph thread"
        enum status "RUNNING | WAITING_APPROVAL | WAITING_INPUT | COMPLETED | FAILED"
        string provider
        string model
        int input_tokens
        int output_tokens
        numeric estimated_cost_usd
        int latency_ms
        jsonb report
    }
    AGENT_STEPS {
        uuid id PK
        uuid agent_run_id FK
        string node
        string tool_name "nullable"
        jsonb tool_args_redacted
        enum status "OK | ERROR | SKIPPED"
        int latency_ms
        text error
    }
    AUDIT_LOGS {
        bigint id PK
        enum actor_type "USER | AGENT | MCP | SYSTEM"
        uuid actor_user_id FK
        string action
        string resource_type
        string resource_id
        jsonb details
        string request_id
        timestamptz occurred_at
    }
    EVAL_RUNS {
        uuid id PK
        string suite
        string git_sha
        jsonb config "provider, model, retrieval params"
    }
    EVAL_RESULTS {
        uuid id PK
        uuid eval_run_id FK
        string scenario_id
        jsonb metrics
        bool passed
    }
    REFRESH_TOKENS {
        uuid id PK
        uuid user_id FK
        string token_hash
        uuid family_id "rotation / reuse detection"
        timestamptz expires_at
        timestamptz revoked_at
    }
    API_TOKENS {
        uuid id PK
        uuid user_id FK
        string token_hash
        string name
        timestamptz expires_at
    }
```

## Notes on specific choices

- **Equipment topology** (`powered_by_id`, `connected_via_id`) is first-class because
  diagnosis depends on it: if EQ-104 is silent while a neighbour on the same power supply
  and gateway still reports, power and communications are unlikely causes.
- **Telemetry** is a deliberately small time-series table (hourly synthetic readings over
  the last 7 days). It exists because "stopped transmitting for three hours" must be *checkable
  evidence* (`last_seen_at`, RSSI, battery voltage), not something the model takes on faith.
  It is not a TSDB and is not meant to scale.
- **`document_chunks.embedding` dimension** is fixed at migration time from configuration.
  Changing the embedding model is a migration + re-embedding job, and `embedding_model` is
  stored per chunk so a mismatch is detectable.
- **`content_tsv`** is a generated column with a GIN index; dense vectors use an HNSW index.
- **LangGraph checkpoint tables** are created and owned by `langgraph-checkpoint-postgres`
  in a separate schema (`agent_checkpoints`); application tables never reference them by
  foreign key — the link is `agent_runs.thread_id`.
- **Synthetic data** comes from `fieldops.synthetic` (catalog of fictional models and
  failure modes → deterministic generator). Each incident carries a ground-truth failure
  mode for evaluation; for unresolved incidents it is **never persisted**, otherwise the
  agent under test could read the answer.
- **Roles** are an enum plus an in-code permission matrix rather than a roles/permissions
  table pair: three fixed roles do not justify a dynamic RBAC editor. Trade-off documented
  in [security.md](security.md).
