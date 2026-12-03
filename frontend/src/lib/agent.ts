"use client";

import { useCallback, useRef, useState } from "react";

import { api, ApiError } from "@/lib/api/client";
import { reportSchema, runDetailSchema, type Report, type RunDetail } from "@/lib/api/schemas";
import { streamEvents, type SseEvent } from "@/lib/api/sse";

export type TimelineItem =
  | { kind: "node"; key: string; node: string; details: Record<string, unknown> }
  | {
      kind: "tool";
      key: string;
      node: string;
      tool: string;
      arguments: Record<string, unknown>;
      ok?: boolean;
      error?: string | null;
    };

export type Pending =
  | { type: "clarification"; question: string; candidates: string[] }
  | {
      type: "approval_required";
      intervention_reference: string;
      action_type: string;
      risk_level: string;
      expires_at?: string | null;
    };

export type RunPhase =
  "idle" | "streaming" | "waiting_input" | "waiting_approval" | "completed" | "failed";

export type RunState = {
  runId: string | null;
  phase: RunPhase;
  timeline: TimelineItem[];
  pending: Pending | null;
  report: Report | null;
  error: string | null;
};

const INITIAL: RunState = {
  runId: null,
  phase: "idle",
  timeline: [],
  pending: null,
  report: null,
  error: null,
};

/** Pure reducer from one SSE event to the next state (unit-tested). */
export function applyEvent(state: RunState, { event, data }: SseEvent): RunState {
  switch (event) {
    case "run.started":
      return { ...state, runId: String(data.run_id), phase: "streaming", error: null };
    case "node.completed":
      return {
        ...state,
        timeline: [
          ...state.timeline,
          {
            kind: "node",
            key: `node-${String(data.sequence)}`,
            node: String(data.node),
            details: data,
          },
        ],
      };
    case "tool.called":
      return {
        ...state,
        timeline: [
          ...state.timeline,
          {
            kind: "tool",
            key: `tool-${state.timeline.length}`,
            node: String(data.node),
            tool: String(data.tool),
            arguments: (data.arguments as Record<string, unknown>) ?? {},
          },
        ],
      };
    case "tool.result": {
      // Results arrive in call order per tool; complete the oldest open call of that tool.
      const index = state.timeline.findIndex(
        (item) => item.kind === "tool" && item.tool === data.tool && item.ok === undefined,
      );
      if (index === -1) return state;
      const timeline = [...state.timeline];
      const item = timeline[index];
      if (item?.kind === "tool") {
        timeline[index] = { ...item, ok: Boolean(data.ok), error: (data.error as string) ?? null };
      }
      return { ...state, timeline };
    }
    case "clarification.required":
      return {
        ...state,
        phase: "waiting_input",
        pending: {
          type: "clarification",
          question: String(data.question ?? "Which equipment is concerned?"),
          candidates: Array.isArray(data.candidates) ? data.candidates.map(String) : [],
        },
      };
    case "approval.required":
      return {
        ...state,
        phase: "waiting_approval",
        pending: {
          type: "approval_required",
          intervention_reference: String(data.intervention_reference),
          action_type: String(data.action_type),
          risk_level: String(data.risk_level),
          expires_at: (data.expires_at as string | null) ?? null,
        },
      };
    case "run.completed": {
      const parsed = reportSchema.safeParse(data.report);
      return {
        ...state,
        phase: "completed",
        pending: null,
        report: parsed.success ? parsed.data : null,
        error: parsed.success ? null : "The report could not be read.",
      };
    }
    case "run.failed":
      return { ...state, phase: "failed", pending: null, error: String(data.error ?? "") };
    default:
      return state;
  }
}

const PHASE_BY_STATUS: Record<RunDetail["status"], RunPhase> = {
  RUNNING: "streaming",
  WAITING_INPUT: "waiting_input",
  WAITING_APPROVAL: "waiting_approval",
  COMPLETED: "completed",
  FAILED: "failed",
};

/** State of a run as persisted (used when reopening a run). */
export function stateFromDetail(detail: RunDetail): RunState {
  return {
    runId: detail.id,
    phase: PHASE_BY_STATUS[detail.status],
    timeline: detail.steps.map((step) => ({
      kind: "node",
      key: `node-${step.sequence}`,
      node: step.node,
      details: step.details,
    })),
    pending: (detail.pending as Pending | null) ?? null,
    report: detail.report,
    error: detail.error,
  };
}

export function useAgentRun() {
  const [state, setState] = useState<RunState>(INITIAL);
  const active = useRef<AbortController | null>(null);

  const consume = useCallback(async (path: string, body?: unknown, method?: string) => {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setState((s) => ({ ...s, phase: "streaming", error: null }));
    try {
      await streamEvents(path, (event) => setState((s) => applyEvent(s, event)), {
        body,
        method,
        signal: controller.signal,
      });
      // A stream that ends without a terminal event: keep what was shown, stop spinning.
      setState((s) => (s.phase === "streaming" ? { ...s, phase: "idle" } : s));
    } catch (error) {
      if (controller.signal.aborted) return;
      setState((s) => ({
        ...s,
        phase: "failed",
        error: error instanceof ApiError ? error.detail : "The connection to the agent was lost.",
      }));
    }
  }, []);

  const reset = useCallback(() => {
    active.current?.abort();
    setState(INITIAL);
  }, []);

  const start = useCallback(
    (path: string, body: unknown) => {
      setState({ ...INITIAL, phase: "streaming" });
      return consume(path, body);
    },
    [consume],
  );

  const answer = useCallback(
    (runId: string, text: string) => {
      setState((s) => ({ ...s, pending: null }));
      return consume(`/agent-runs/${runId}/input`, { answer: text });
    },
    [consume],
  );

  /** Reload a run from the API; follow it live if it is executing. */
  const load = useCallback(
    async (runId: string) => {
      const detail = await api(`/agent-runs/${runId}`, runDetailSchema);
      setState(stateFromDetail(detail));
      if (detail.executing || detail.status === "RUNNING") {
        await consume(`/agent-runs/${runId}/events`, undefined, "GET");
        const fresh = await api(`/agent-runs/${runId}`, runDetailSchema);
        setState(stateFromDetail(fresh));
      }
    },
    [consume],
  );

  return { state, start, answer, load, reset };
}
