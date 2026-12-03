import { applyEvent, stateFromDetail, type RunState } from "./agent";
import type { RunDetail } from "./api/schemas";

const initial: RunState = {
  runId: null,
  phase: "idle",
  timeline: [],
  pending: null,
  report: null,
  error: null,
};

const report = {
  outcome: "DIAGNOSED",
  summary: "Modem offline after firmware update.",
  probable_causes: [],
  retrieved_evidence: [],
  model_interpretation: [],
  unsupported_or_missing: [],
  documentation_refs: [],
  historical_incidents: [],
  recommended_actions: [],
  errors: [],
  generated_by: "fake",
};

function run(events: { event: string; data: Record<string, unknown> }[]) {
  return events.reduce(applyEvent, initial);
}

describe("applyEvent", () => {
  it("builds the timeline and pairs tool results with their calls", () => {
    const state = run([
      { event: "run.started", data: { run_id: "r1" } },
      { event: "tool.called", data: { node: "equipment_data", tool: "get_equipment" } },
      { event: "tool.called", data: { node: "equipment_data", tool: "get_telemetry_window" } },
      { event: "tool.result", data: { tool: "get_telemetry_window", ok: false, error: "boom" } },
      { event: "tool.result", data: { tool: "get_equipment", ok: true } },
      { event: "node.completed", data: { node: "equipment_data", sequence: 3 } },
    ]);
    expect(state.runId).toBe("r1");
    expect(state.phase).toBe("streaming");
    expect(state.timeline).toMatchObject([
      { kind: "tool", tool: "get_equipment", ok: true },
      { kind: "tool", tool: "get_telemetry_window", ok: false, error: "boom" },
      { kind: "node", node: "equipment_data", key: "node-3" },
    ]);
  });

  it("ignores a result without an open call", () => {
    const state = run([{ event: "tool.result", data: { tool: "x", ok: true } }]);
    expect(state).toEqual(initial);
  });

  it("waits for input on clarification", () => {
    const state = run([
      { event: "clarification.required", data: { question: "Which one?", candidates: ["EQ-1"] } },
    ]);
    expect(state.phase).toBe("waiting_input");
    expect(state.pending).toEqual({
      type: "clarification",
      question: "Which one?",
      candidates: ["EQ-1"],
    });
  });

  it("waits for approval with the intervention reference", () => {
    const state = run([
      {
        event: "approval.required",
        data: {
          intervention_reference: "INT-2026-0001",
          action_type: "REMOTE_RESTART",
          risk_level: "MEDIUM",
        },
      },
    ]);
    expect(state.phase).toBe("waiting_approval");
    expect(state.pending).toMatchObject({ intervention_reference: "INT-2026-0001" });
  });

  it("completes with a validated report", () => {
    const state = run([{ event: "run.completed", data: { report } }]);
    expect(state.phase).toBe("completed");
    expect(state.report?.outcome).toBe("DIAGNOSED");
    expect(state.error).toBeNull();
  });

  it("reports an unreadable report instead of rendering it", () => {
    const state = run([{ event: "run.completed", data: { report: { outcome: 1 } } }]);
    expect(state.report).toBeNull();
    expect(state.error).toMatch(/could not be read/);
  });

  it("fails with the server error", () => {
    const state = run([{ event: "run.failed", data: { error: "LLM timeout" } }]);
    expect(state).toMatchObject({ phase: "failed", error: "LLM timeout", pending: null });
  });
});

describe("stateFromDetail", () => {
  it("maps a persisted run waiting for approval", () => {
    const detail = {
      id: "r1",
      status: "WAITING_APPROVAL",
      steps: [{ sequence: 1, node: "classify", details: {}, created_at: "" }],
      pending: { type: "approval_required", intervention_reference: "INT-2026-0002" },
      report: null,
      error: null,
    } as unknown as RunDetail;
    const state = stateFromDetail(detail);
    expect(state.phase).toBe("waiting_approval");
    expect(state.timeline).toHaveLength(1);
    expect(state.pending).toMatchObject({ intervention_reference: "INT-2026-0002" });
  });
});
