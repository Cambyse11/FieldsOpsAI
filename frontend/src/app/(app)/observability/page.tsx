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
import { page, runListItemSchema, runStatusSchema } from "@/lib/api/schemas";
import { formatCost, formatDateTime, formatDuration } from "@/lib/format";
import { useSession } from "@/lib/session";

const LIMIT = 25;

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-muted-foreground text-sm font-medium">{label}</CardTitle>
      </CardHeader>
      <CardContent className="text-2xl font-semibold">{value}</CardContent>
    </Card>
  );
}

export default function ObservabilityPage() {
  const { can } = useSession();
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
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
  const tokens = items.reduce((sum, r) => sum + r.input_tokens + r.output_tokens, 0);
  const priced = items.filter((r) => r.estimated_cost_usd !== null);
  const cost = priced.reduce((sum, r) => sum + (r.estimated_cost_usd ?? 0), 0);
  const failed = items.filter((r) => r.status === "FAILED").length;

  return (
    <>
      <PageHeader
        title="Observability"
        description="Every agent run with its status, token usage and estimated cost."
      />
      <div className="mb-6 grid gap-4 sm:grid-cols-4">
        <Stat label="Runs (all time)" value={runs.data ? String(runs.data.total) : "…"} />
        <Stat label="Tokens (this page)" value={tokens.toLocaleString("en-GB")} />
        <Stat
          label="Est. cost (this page)"
          value={priced.length ? formatCost(cost) : "not priced"}
        />
        <Stat label="Failed (this page)" value={String(failed)} />
      </div>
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
                    <TableHead className="text-right">Duration</TableHead>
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
                        {formatDuration(r.started_at, r.completed_at)}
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
