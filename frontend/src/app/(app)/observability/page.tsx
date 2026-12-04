"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import {
  Empty,
  FilterSelect,
  Forbidden,
  Loading,
  PageHeader,
  Pager,
  QueryError,
  StatusBadge,
} from "@/components/common";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api, query } from "@/lib/api/client";
import {
  page,
  runListItemSchema,
  runMetricsSchema,
  runStatusSchema,
  type RunMetrics,
} from "@/lib/api/schemas";
import { formatCost, formatDateTime, formatMs, formatPercent, humanize } from "@/lib/format";
import { useSession } from "@/lib/session";

const LIMIT = 25;

const WINDOWS = [1, 7, 30, 90] as const;

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-muted-foreground text-sm font-medium">{label}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="text-2xl font-semibold">{value}</div>
        {hint && <div className="text-muted-foreground mt-1 text-xs">{hint}</div>}
      </CardContent>
    </Card>
  );
}

function Metrics({ metrics }: { metrics: RunMetrics }) {
  const a = metrics.approvals;
  return (
    <div className="mb-6 space-y-4" data-testid="run-metrics">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Agent runs"
          value={String(metrics.runs)}
          hint={Object.entries(metrics.by_status)
            .map(([status, n]) => `${humanize(status)} ${n}`)
            .join(" · ")}
        />
        <Stat
          label="Run time p50 / p95"
          value={`${formatMs(metrics.run_active_time.p50_ms)} / ${formatMs(metrics.run_active_time.p95_ms)}`}
          hint={`${metrics.run_active_time.count} completed runs, waits excluded`}
        />
        <Stat
          label="Model call p50 / p95"
          value={`${formatMs(metrics.model_call_latency.p50_ms)} / ${formatMs(metrics.model_call_latency.p95_ms)}`}
          hint={`${metrics.model_call_latency.count} calls · ${Object.keys(metrics.by_provider).join(", ") || "no provider"}`}
        />
        <Stat
          label="Tokens in / out"
          value={`${metrics.input_tokens.toLocaleString("en-GB")} / ${metrics.output_tokens.toLocaleString("en-GB")}`}
          hint={
            metrics.priced_runs
              ? `Est. cost ${formatCost(metrics.estimated_cost_usd)} (${metrics.priced_runs} priced runs)`
              : "No cost estimate: prices not configured"
          }
        />
        <Stat
          label="Tool failure rate"
          value={formatPercent(metrics.tool_failure_rate)}
          hint={`${metrics.tool_calls} tool calls`}
        />
        <Stat
          label="Approval rate"
          value={formatPercent(a.approval_rate)}
          hint={`${a.proposed} proposed · ${a.approved} approved · ${a.rejected} rejected · ${a.pending} pending · ${a.executed} executed`}
        />
      </div>
      {metrics.tools.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Tools</CardTitle>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Tool</TableHead>
                  <TableHead className="text-right">Calls</TableHead>
                  <TableHead className="text-right">Failures</TableHead>
                  <TableHead className="text-right">Failure rate</TableHead>
                  <TableHead className="text-right">p95</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {metrics.tools.map((tool) => (
                  <TableRow key={tool.tool}>
                    <TableCell className="font-mono text-xs">{tool.tool}</TableCell>
                    <TableCell className="text-right">{tool.calls}</TableCell>
                    <TableCell className="text-right">{tool.failures}</TableCell>
                    <TableCell className="text-right">{formatPercent(tool.failure_rate)}</TableCell>
                    <TableCell className="text-right">{formatMs(tool.p95_ms)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default function ObservabilityPage() {
  const { can } = useSession();
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [days, setDays] = useState<number>(30);
  const metrics = useQuery({
    queryKey: ["observability-metrics", days],
    queryFn: () => api(`/observability/metrics${query({ days })}`, runMetricsSchema),
    enabled: can("observability:read"),
  });
  const filters = { status, offset, limit: LIMIT };
  const runs = useQuery({
    queryKey: ["agent-runs", "all", filters],
    queryFn: () => api(`/agent-runs${query(filters)}`, page(runListItemSchema)),
    placeholderData: keepPreviousData,
    enabled: can("observability:read"),
  });

  if (!can("observability:read")) {
    return <Forbidden what="Observability is available to engineers and administrators." />;
  }

  const items = runs.data?.items ?? [];

  return (
    <>
      <PageHeader
        title="Observability"
        description="Agent runs from the application's own records: volume, latency, tokens, cost, tool failures and approvals."
        actions={
          <div className="flex gap-1" role="group" aria-label="Metrics window">
            {WINDOWS.map((d) => (
              <button
                key={d}
                type="button"
                aria-pressed={days === d}
                className="aria-pressed:bg-primary aria-pressed:text-primary-foreground rounded-md border px-2 py-1 text-xs"
                onClick={() => setDays(d)}
              >
                {d === 1 ? "24 h" : `${d} days`}
              </button>
            ))}
          </div>
        }
      />
      {metrics.isPending ? (
        <Loading rows={4} />
      ) : metrics.isError ? (
        <QueryError error={metrics.error} />
      ) : (
        <Metrics metrics={metrics.data} />
      )}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-base">Agent runs</CardTitle>
          <FilterSelect
            label="Status"
            value={status}
            options={runStatusSchema.options}
            onChange={(v) => {
              setStatus(v);
              setOffset(0);
            }}
          />
        </CardHeader>
        <CardContent>
          {runs.isPending ? (
            <Loading rows={8} />
          ) : runs.isError ? (
            <QueryError error={runs.error} />
          ) : items.length === 0 ? (
            <Empty>No run.</Empty>
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Started</TableHead>
                    <TableHead>User</TableHead>
                    <TableHead>Request</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Outcome</TableHead>
                    <TableHead>Provider</TableHead>
                    <TableHead className="text-right">Tokens in/out</TableHead>
                    <TableHead className="text-right">Cost</TableHead>
                    <TableHead className="text-right">Run time</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell className="text-muted-foreground whitespace-nowrap">
                        {formatDateTime(r.started_at)}
                      </TableCell>
                      <TableCell className="text-xs">{r.user_email}</TableCell>
                      <TableCell className="max-w-72 truncate">
                        <Link className="underline" href={`/observability/runs/${r.id}`}>
                          {r.request}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <StatusBadge value={r.status} />
                      </TableCell>
                      <TableCell>{r.outcome ? <StatusBadge value={r.outcome} /> : "—"}</TableCell>
                      <TableCell className="text-xs">{r.provider}</TableCell>
                      <TableCell className="text-right font-mono text-xs">
                        {r.input_tokens}/{r.output_tokens}
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs">
                        {formatCost(r.estimated_cost_usd)}
                      </TableCell>
                      <TableCell className="text-right text-xs">
                        {formatMs(r.active_ms || null)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <Pager total={runs.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
            </>
          )}
        </CardContent>
      </Card>
    </>
  );
}
