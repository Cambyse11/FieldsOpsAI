# 0003 — Controlled LangGraph workflow instead of a free agent loop
- Status: Accepted
- Date: 2026-11-30

## Context
The diagnostic process has a known shape (identify → gather evidence → analyze → validate
→ plan → approve → execute → report), hard policy constraints (no write without approval),
and must pause for hours waiting for a human, then resume reliably.

## Decision
Use **LangGraph** with an explicit `StateGraph`: typed state, deterministic nodes where
possible, LLM nodes only where language understanding is needed, conditional edges for
routing, `interrupt()` for clarification and approval, and the Postgres checkpointer for
persistence. The LLM gets bounded autonomy in one place only: requesting extra **read-only**
tools during diagnostic analysis (max 3 rounds).

## Alternatives considered
- **Single ReAct agent with all tools**: least code, but policy depends on the model
  following instructions, behavior is hard to test, and "write only after approval" cannot
  be guaranteed structurally.
- **Hand-written state machine**: full control and no dependency, but we would re-implement
  checkpointing, interrupt/resume, streaming of intermediate steps, and parallel fan-out.
- **Other frameworks** (CrewAI, AutoGen/AG2, OpenAI Agents SDK): oriented toward
  multi-agent conversation or tied to one provider; less explicit control over the graph.

## Consequences
- + Policies are enforced by graph topology, testable with a fake LLM, branch by branch.
- + Durable human-in-the-loop via checkpoints.
- − Dependency on a fast-moving library (major versions recently); mitigated by keeping
  node logic in plain functions over our own Pydantic state and by pinning versions.
- − Less "agentic" flexibility than a free loop — a deliberate trade for predictability.
