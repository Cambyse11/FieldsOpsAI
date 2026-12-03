"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { z } from "zod";

import { Empty, Loading, PageHeader, QueryError, StatusBadge } from "@/components/common";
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
  equipmentStatusSchema,
  incidentSummarySchema,
  interventionSummarySchema,
  page,
  runListItemSchema,
} from "@/lib/api/schemas";
import { formatRelative, humanize } from "@/lib/format";
import { useSession } from "@/lib/session";

const STATUSES = equipmentStatusSchema.options;
const STATUS_COLORS: Record<string, string> = {
  OPERATIONAL: "var(--color-success)",
  DEGRADED: "var(--color-warning)",
  OFFLINE: "var(--color-destructive)",
  MAINTENANCE: "var(--color-primary)",
  DECOMMISSIONED: "var(--color-muted-foreground)",
};

const totalSchema = z.object({ total: z.number() });

/** `limit=1` gives a collection's total without transferring a page. */
function totalQuery(path: string, params: Record<string, string>, enabled = true) {
  return {
    queryKey: ["total", path, params],
    queryFn: async () => (await api(`${path}${query({ ...params, limit: 1 })}`, totalSchema)).total,
    enabled,
  };
}

function Kpi({ label, value, href }: { label: string; value: number | undefined; href: string }) {
  return (
    <Link href={href}>
      <Card className="hover:bg-muted/50 transition-colors">
        <CardHeader className="pb-2">
          <CardTitle className="text-muted-foreground text-sm font-medium">{label}</CardTitle>
        </CardHeader>
        <CardContent className="text-3xl font-semibold">{value ?? "…"}</CardContent>
      </Card>
    </Link>
  );
}

export default function DashboardPage() {
  const { can, user } = useSession();
  const open = useQuery(totalQuery("/incidents", { status: "OPEN" }));
  const investigating = useQuery(totalQuery("/incidents", { status: "INVESTIGATING" }));
  const pending = useQuery(
    totalQuery("/interventions", { status: "PENDING_APPROVAL" }, can("interventions:read")),
  );
  const byStatus = useQueries({
    queries: STATUSES.map((status) => totalQuery("/equipment", { status }, can("equipment:read"))),
  });
  const recentIncidents = useQuery({
    queryKey: ["incidents", "recent"],
    queryFn: () => api(`/incidents${query({ limit: 6 })}`, page(incidentSummarySchema)),
  });
  const recentRuns = useQuery({
    queryKey: ["agent-runs", "recent"],
    queryFn: () => api(`/agent-runs${query({ limit: 6 })}`, page(runListItemSchema)),
    enabled: can("agent:run"),
  });
  const approvals = useQuery({
    queryKey: ["interventions", "pending", "dashboard"],
    queryFn: () =>
      api(
        `/interventions${query({ status: "PENDING_APPROVAL", limit: 5 })}`,
        page(interventionSummarySchema),
      ),
    enabled: can("interventions:read"),
  });

  const chart = STATUSES.map((status, i) => ({
    status,
    label: humanize(status),
    count: byStatus[i]?.data ?? 0,
  }));

  return (
    <>
      <PageHeader
        title="Dashboard"
        description={`Signed in as ${user.full_name} (${humanize(user.role)}).`}
      />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Open incidents" value={open.data} href="/incidents?status=OPEN" />
        <Kpi
          label="Investigating"
          value={investigating.data}
          href="/incidents?status=INVESTIGATING"
        />
        {can("interventions:read") && (
          <Kpi label="Pending approvals" value={pending.data} href="/approvals" />
        )}
        {can("equipment:read") && (
          <Kpi
            label="Equipment offline"
            value={byStatus[STATUSES.indexOf("OFFLINE")]?.data}
            href="/equipment?status=OFFLINE"
          />
        )}
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        {can("equipment:read") && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Equipment by status</CardTitle>
            </CardHeader>
            <CardContent className="h-64" aria-label="Equipment count by status">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chart} margin={{ left: -20 }}>
                  <CartesianGrid vertical={false} strokeDasharray="3 3" />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                  <Tooltip cursor={{ fill: "var(--color-muted)" }} />
                  <Bar dataKey="count" name="Equipment" radius={[4, 4, 0, 0]}>
                    {chart.map((d) => (
                      <Cell key={d.status} fill={STATUS_COLORS[d.status]} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        )}

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Latest incidents</CardTitle>
          </CardHeader>
          <CardContent>
            {recentIncidents.isPending ? (
              <Loading />
            ) : recentIncidents.isError ? (
              <QueryError error={recentIncidents.error} />
            ) : (
              <Table>
                <TableBody>
                  {recentIncidents.data.items.map((i) => (
                    <TableRow key={i.reference}>
                      <TableCell>
                        <Link className="font-mono underline" href={`/incidents/${i.reference}`}>
                          {i.reference}
                        </Link>
                      </TableCell>
                      <TableCell>{i.equipment_tag}</TableCell>
                      <TableCell>{humanize(i.type)}</TableCell>
                      <TableCell>
                        <StatusBadge value={i.severity} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {formatRelative(i.opened_at)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        {can("interventions:read") && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Waiting for approval</CardTitle>
            </CardHeader>
            <CardContent>
              {approvals.isPending ? (
                <Loading />
              ) : approvals.isError ? (
                <QueryError error={approvals.error} />
              ) : approvals.data.items.length === 0 ? (
                <Empty>Nothing is waiting for approval.</Empty>
              ) : (
                <Table>
                  <TableBody>
                    {approvals.data.items.map((i) => (
                      <TableRow key={i.reference}>
                        <TableCell className="font-mono">{i.reference}</TableCell>
                        <TableCell>{humanize(i.action_type)}</TableCell>
                        <TableCell>{i.equipment_tag}</TableCell>
                        <TableCell>
                          <StatusBadge
                            value={i.risk_level}
                            label={`${humanize(i.risk_level)} risk`}
                          />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        )}

        {can("agent:run") && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                {can("observability:read") ? "Latest agent runs" : "Your latest agent runs"}
              </CardTitle>
            </CardHeader>
            <CardContent>
              {recentRuns.isPending ? (
                <Loading />
              ) : recentRuns.isError ? (
                <QueryError error={recentRuns.error} />
              ) : recentRuns.data.items.length === 0 ? (
                <Empty>No agent run yet.</Empty>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Request</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Started</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {recentRuns.data.items.map((run) => (
                      <TableRow key={run.id}>
                        <TableCell className="max-w-64 truncate">
                          <Link className="underline" href={`/assistant?run=${run.id}`}>
                            {run.request}
                          </Link>
                        </TableCell>
                        <TableCell>
                          <StatusBadge value={run.status} />
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {formatRelative(run.started_at)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </>
  );
}
