# 0005 — Human approval for every state-changing action
- Status: Accepted
- Date: 2026-11-30

## Context
Field interventions cost money, dispatch people, and can take equipment offline. LLM
diagnoses can be wrong, and documents can carry prompt injections. Accountability requires
a named human decision.

## Decision
- The agent can only **propose** actions from a closed catalog (e.g. `CREATE_WORK_ORDER`,
  `SCHEDULE_SITE_VISIT`, `REMOTE_RESTART`), each with a risk level and required approver role.
- `HUMAN_APPROVAL` is a LangGraph `interrupt()`; the **approval record in the database** is
  the source of truth, created through an authenticated endpoint with RBAC, separation of
  duties (requester ≠ approver) and an `Idempotency-Key`.
- Execution goes through a `FieldGateway` interface using the intervention's unique
  idempotency key; the shipped implementation is a clearly labeled simulation.
- Proposals expire (default 24h).

## Alternatives considered
- **Autonomous execution for low-risk actions**: faster, and a realistic future option, but
  it should be earned with measured evaluation data, not granted on day one.
- **Approval stored only in graph state**: simpler, but not queryable, not auditable, and
  tied to checkpoint retention.

## Consequences
- + A successful prompt injection can at worst yield a bad proposal shown to a human with its evidence.
- + Approval rate and rejection reasons become measurable product metrics.
- − Added latency and UI work (Approval Center). Accepted: it *is* the product's trust model.
