"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { ReportView } from "@/components/agent/report-view";
import { NODE_LABELS } from "@/components/agent/run-console";
import { Field, Loading, PageHeader, QueryError, StatusBadge } from "@/components/common";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api/client";
import { runDetailSchema } from "@/lib/api/schemas";
import { formatCost, formatDateTime, formatDuration, humanize } from "@/lib/format";

export default function RunDetailPage() {
  const { id } = useParams<{ id: string }>();
  const run = useQuery({
    queryKey: ["agent-run", id],
    queryFn: () => api(`/agent-runs/${encodeURIComponent(id)}`, runDetailSchema),
  });

  if (run.isPending) return <Loading rows={6} />;
  if (run.isError) return <QueryError error={run.error} />;
  const r = run.data;

  return (
    <>
      <PageHeader
        title="Agent run"
        description={r.request}
        actions={
          <>
            <StatusBadge value={r.status} />
            {r.outcome && <StatusBadge value={r.outcome} />}
          </>
        }
      />
      <Card className="mb-4">
        <CardContent className="pt-6">
          <dl className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
            <Field label="Provider">{r.provider}</Field>
            <Field label="Prompt version">{r.prompt_version ?? "—"}</Field>
            <Field label="Tokens in / out">
              {r.input_tokens} / {r.output_tokens}
            </Field>
            <Field label="Estimated cost">{formatCost(r.estimated_cost_usd)}</Field>
            <Field label="Started">{formatDateTime(r.started_at)}</Field>
            <Field label="Duration">{formatDuration(r.started_at, r.completed_at)}</Field>
          </dl>
        </CardContent>
      </Card>

      {r.error && (
        <Alert variant="destructive" className="mb-4">
          <AlertTitle>Error</AlertTitle>
          <AlertDescription>{r.error}</AlertDescription>
        </Alert>
      )}

      <Card className="mb-4">
        <CardHeader>
          <CardTitle className="text-base">Graph steps ({r.steps.length})</CardTitle>
        </CardHeader>
        <CardContent>
          <ol className="space-y-2">
            {r.steps.map((step) => (
              <li key={step.sequence}>
                <details className="rounded-md border p-2">
                  <summary className="cursor-pointer text-sm">
                    <span className="text-muted-foreground font-mono text-xs">
                      #{step.sequence}
                    </span>{" "}
                    {NODE_LABELS[step.node] ?? humanize(step.node)}{" "}
                    <span className="text-muted-foreground font-mono text-xs">({step.node})</span>
                  </summary>
                  <pre className="bg-muted mt-2 max-h-96 overflow-auto rounded p-2 text-xs">
                    {JSON.stringify(step.details, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>

      {r.report && <ReportView report={r.report} />}
    </>
  );
}
