"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CircleDot, LoaderCircle, ShieldAlert, Wrench, XCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { ReportView } from "@/components/agent/report-view";
import { StatusBadge } from "@/components/common";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { RunState, TimelineItem } from "@/lib/agent";
import { api } from "@/lib/api/client";
import { runDetailSchema } from "@/lib/api/schemas";
import { formatDateTime, humanize } from "@/lib/format";

export const NODE_LABELS: Record<string, string> = {
  classify: "Classified the request",
  identify_entity: "Identified the equipment",
  equipment_data: "Read equipment record and telemetry",
  document_retrieval: "Searched the documentation",
  incident_history: "Searched resolved incidents",
  analyze: "Analyzed the evidence",
  run_tools: "Ran requested read-only tools",
  validate_evidence: "Validated evidence and confidence",
  plan_actions: "Planned actions",
  human_approval: "Human approval",
  execute_action: "Executed the approved action",
  answer_retrieval: "Searched the documentation",
  answer: "Wrote the answer",
  final_report: "Wrote the report",
};

function nodeSummary(details: Record<string, unknown>): string | null {
  const evidence = details.evidence as unknown[] | undefined;
  const confidence = details.confidence as { level: string }[] | undefined;
  const equipment = details.equipment as { tag?: string } | undefined;
  if (confidence?.length) return `Top confidence: ${humanize(confidence[0]?.level ?? "")}`;
  if (evidence?.length) return `${evidence.length} evidence item(s)`;
  if (equipment?.tag) return equipment.tag;
  return null;
}

function TimelineRow({ item }: { item: TimelineItem }) {
  if (item.kind === "tool") {
    return (
      <li className="text-muted-foreground flex items-center gap-2 pl-6 text-xs">
        {item.ok === undefined ? (
          <LoaderCircle className="size-3.5 animate-spin" aria-label="running" />
        ) : item.ok ? (
          <Wrench className="size-3.5" aria-label="tool succeeded" />
        ) : (
          <XCircle className="text-destructive size-3.5" aria-label="tool failed" />
        )}
        <span className="font-mono">{item.tool}</span>
        {item.error && <span className="text-destructive">— {item.error}</span>}
      </li>
    );
  }
  const summary = nodeSummary(item.details);
  return (
    <li className="flex items-center gap-2 text-sm">
      <CheckCircle2 className="text-success size-4" aria-hidden />
      <span>{NODE_LABELS[item.node] ?? humanize(item.node)}</span>
      {summary && <span className="text-muted-foreground text-xs">· {summary}</span>}
    </li>
  );
}

function Clarification({
  question,
  candidates,
  onAnswer,
}: {
  question: string;
  candidates: string[];
  onAnswer: (answer: string) => void;
}) {
  const [value, setValue] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    if (value.trim()) onAnswer(value.trim());
  }
  return (
    <Alert>
      <CircleDot aria-hidden />
      <AlertTitle>The assistant needs more information</AlertTitle>
      <AlertDescription className="space-y-3">
        <p>{question}</p>
        {candidates.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {candidates.map((tag) => (
              <Button key={tag} size="sm" variant="outline" onClick={() => onAnswer(tag)}>
                {tag}
              </Button>
            ))}
          </div>
        )}
        <form onSubmit={submit} className="flex gap-2">
          <Input
            aria-label="Your answer"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder="e.g. EQ-104"
          />
          <Button type="submit">Answer</Button>
        </form>
      </AlertDescription>
    </Alert>
  );
}

/** While a run waits for approval elsewhere, poll its status and reload once it moves on. */
function useApprovalWatch(runId: string | null, waiting: boolean, onChange: () => void) {
  const status = useQuery({
    queryKey: ["agent-run-status", runId],
    queryFn: () => api(`/agent-runs/${runId}`, runDetailSchema),
    enabled: Boolean(runId) && waiting,
    refetchInterval: 4000,
  });
  const moved = Boolean(waiting && status.data && status.data.status !== "WAITING_APPROVAL");
  const latest = useRef(onChange);
  useEffect(() => {
    latest.current = onChange;
  });
  useEffect(() => {
    if (moved) latest.current();
  }, [moved]);
}

export function RunConsole({
  state,
  onAnswer,
  onReload,
}: {
  state: RunState;
  onAnswer: (runId: string, answer: string) => void;
  onReload: (runId: string) => void;
}) {
  const { runId, phase, pending } = state;
  const reload = () => {
    if (runId) onReload(runId);
  };
  useApprovalWatch(runId, phase === "waiting_approval", reload);

  if (phase === "idle" && state.timeline.length === 0) return null;
  return (
    <div className="space-y-4" data-testid="run-console" data-phase={phase}>
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle className="text-base">Agent progress</CardTitle>
          <div className="text-muted-foreground flex items-center gap-2 text-xs">
            {phase === "streaming" && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
            <StatusBadge value={phase.toUpperCase()} label={humanize(phase)} />
            {runId && (
              <Link className="underline" href={`/assistant?run=${runId}`}>
                Run link
              </Link>
            )}
          </div>
        </CardHeader>
        <CardContent>
          <ol className="space-y-1.5" aria-label="Agent steps">
            {state.timeline.map((item) => (
              <TimelineRow key={item.key} item={item} />
            ))}
          </ol>
        </CardContent>
      </Card>

      {pending?.type === "clarification" && runId && phase === "waiting_input" && (
        <Clarification
          question={pending.question}
          candidates={pending.candidates}
          onAnswer={(answer) => onAnswer(runId, answer)}
        />
      )}

      {pending?.type === "approval_required" && phase === "waiting_approval" && (
        <Alert data-testid="approval-required">
          <ShieldAlert aria-hidden />
          <AlertTitle>Human approval required</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              The assistant proposed <strong>{humanize(pending.action_type)}</strong> (
              {humanize(pending.risk_level)} risk) as intervention{" "}
              <Link className="font-mono underline" href="/approvals">
                {pending.intervention_reference}
              </Link>
              . Nothing is executed until a qualified person approves it.
            </p>
            {pending.expires_at && (
              <p className="text-xs">Expires {formatDateTime(pending.expires_at)}.</p>
            )}
            <p className="text-xs">This page updates when a decision is made.</p>
          </AlertDescription>
        </Alert>
      )}

      {phase === "failed" && (
        <Alert variant="destructive" role="alert">
          <XCircle aria-hidden />
          <AlertTitle>The run failed</AlertTitle>
          <AlertDescription>{state.error ?? "Unknown error."}</AlertDescription>
        </Alert>
      )}

      {state.report && <ReportView report={state.report} />}
    </div>
  );
}
