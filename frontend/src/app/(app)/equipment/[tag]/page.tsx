"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Empty, Field, Loading, PageHeader, QueryError, StatusBadge } from "@/components/common";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { api, query } from "@/lib/api/client";
import {
  documentSummarySchema,
  equipmentDetailSchema,
  incidentSummarySchema,
  page,
  telemetrySchema,
  type Telemetry,
} from "@/lib/api/schemas";
import { formatDateTime, formatRelative, humanize } from "@/lib/format";
import { useSession } from "@/lib/session";

const WINDOWS = [
  { hours: 24, label: "24 h" },
  { hours: 72, label: "3 days" },
  { hours: 168, label: "7 days" },
];

const tick = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

function bySeries(telemetry: Telemetry) {
  const series = new Map<string, { t: number; value: number }[]>();
  for (const p of telemetry.points) {
    const list = series.get(p.metric) ?? [];
    list.push({ t: new Date(p.recorded_at).getTime(), value: p.value });
    series.set(p.metric, list);
  }
  return [...series.entries()].sort(([a], [b]) => a.localeCompare(b));
}

function TelemetryCharts({ tag }: { tag: string }) {
  const [hours, setHours] = useState(72);
  const telemetry = useQuery({
    queryKey: ["telemetry", tag, hours],
    queryFn: () =>
      api(`/equipment/${encodeURIComponent(tag)}/telemetry${query({ hours })}`, telemetrySchema),
  });
  const series = useMemo(() => (telemetry.data ? bySeries(telemetry.data) : []), [telemetry.data]);

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle className="text-base">Telemetry (UTC)</CardTitle>
        <div className="flex gap-1" role="group" aria-label="Time window">
          {WINDOWS.map((w) => (
            <button
              key={w.hours}
              type="button"
              aria-pressed={hours === w.hours}
              className="aria-pressed:bg-primary aria-pressed:text-primary-foreground rounded-md border px-2 py-1 text-xs"
              onClick={() => setHours(w.hours)}
            >
              {w.label}
            </button>
          ))}
        </div>
      </CardHeader>
      <CardContent>
        {telemetry.isPending ? (
          <Loading />
        ) : telemetry.isError ? (
          <QueryError error={telemetry.error} />
        ) : series.length === 0 ? (
          <Empty>No telemetry in this window — the equipment may be offline.</Empty>
        ) : (
          <div className="grid gap-6 md:grid-cols-2">
            {series.map(([metric, points]) => (
              <figure key={metric}>
                <figcaption className="mb-1 text-xs font-medium">{humanize(metric)}</figcaption>
                <div className="h-40">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={points} margin={{ left: -10, right: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="t"
                        type="number"
                        domain={["dataMin", "dataMax"]}
                        scale="time"
                        tickFormatter={(t: number) => tick.format(t)}
                        tick={{ fontSize: 10 }}
                      />
                      <YAxis tick={{ fontSize: 10 }} domain={["auto", "auto"]} />
                      <Tooltip
                        labelFormatter={(t) => formatDateTime(new Date(Number(t)).toISOString())}
                      />
                      <Line
                        type="monotone"
                        dataKey="value"
                        name={humanize(metric)}
                        stroke="var(--color-chart-1)"
                        dot={false}
                        isAnimationActive={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </figure>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function TagLink({ tag }: { tag: string | null }) {
  if (!tag) return <>—</>;
  return (
    <Link className="font-mono underline" href={`/equipment/${tag}`}>
      {tag}
    </Link>
  );
}

export default function EquipmentDetailPage() {
  const { tag } = useParams<{ tag: string }>();
  const { can } = useSession();
  const equipment = useQuery({
    queryKey: ["equipment", tag],
    queryFn: () => api(`/equipment/${encodeURIComponent(tag)}`, equipmentDetailSchema),
  });
  const incidents = useQuery({
    queryKey: ["equipment", tag, "incidents"],
    queryFn: () =>
      api(
        `/equipment/${encodeURIComponent(tag)}/incidents${query({ limit: 10 })}`,
        page(incidentSummarySchema),
      ),
    enabled: can("incidents:read"),
  });
  const documents = useQuery({
    queryKey: ["equipment", tag, "documents"],
    queryFn: () =>
      api(
        `/equipment/${encodeURIComponent(tag)}/documents${query({ limit: 20 })}`,
        page(documentSummarySchema),
      ),
    enabled: can("documents:read"),
  });

  if (equipment.isPending) return <Loading rows={6} />;
  if (equipment.isError) return <QueryError error={equipment.error} />;
  const e = equipment.data;

  return (
    <>
      <PageHeader
        title={e.tag}
        description={`${e.model_name} (${e.model_code}) — ${e.site_name}`}
        actions={<StatusBadge value={e.status} />}
      />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardContent className="pt-6">
            <dl className="grid grid-cols-2 gap-4">
              <Field label="Category">{humanize(e.category)}</Field>
              <Field label="Manufacturer">{e.manufacturer}</Field>
              <Field label="Firmware">
                {e.firmware_version}
                <span className="text-muted-foreground block text-xs">
                  updated {formatRelative(e.firmware_updated_at)}
                </span>
              </Field>
              <Field label="Last seen">{formatRelative(e.last_seen_at)}</Field>
              <Field label="Installed">{formatDateTime(e.installed_at)}</Field>
              <Field label="Site">{e.site_code}</Field>
            </dl>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Dependencies</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="space-y-3">
              <Field label="Powered by">
                <TagLink tag={e.powered_by_tag} />
              </Field>
              <Field label="Connected via">
                <TagLink tag={e.connected_via_tag} />
              </Field>
              <Field label="Downstream equipment">
                {e.downstream_tags.length === 0 ? (
                  "—"
                ) : (
                  <span className="flex flex-wrap gap-2">
                    {e.downstream_tags.map((t) => (
                      <TagLink key={t} tag={t} />
                    ))}
                  </span>
                )}
              </Field>
            </dl>
          </CardContent>
        </Card>
        {can("documents:read") && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Documentation</CardTitle>
            </CardHeader>
            <CardContent>
              {documents.isPending ? (
                <Loading />
              ) : documents.isError ? (
                <QueryError error={documents.error} />
              ) : documents.data.items.length === 0 ? (
                <Empty>No document for this model.</Empty>
              ) : (
                <ul className="space-y-1 text-sm">
                  {documents.data.items.map((d) => (
                    <li key={d.id}>
                      <span className="font-mono text-xs">{d.reference}</span> {d.title}
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        )}
      </div>

      <div className="mt-4">
        <TelemetryCharts tag={e.tag} />
      </div>

      {can("incidents:read") && (
        <Card className="mt-4">
          <CardHeader>
            <CardTitle className="text-base">Incidents</CardTitle>
          </CardHeader>
          <CardContent>
            {incidents.isPending ? (
              <Loading />
            ) : incidents.isError ? (
              <QueryError error={incidents.error} />
            ) : incidents.data.items.length === 0 ? (
              <Empty>No incident recorded.</Empty>
            ) : (
              <Table>
                <TableBody>
                  {incidents.data.items.map((i) => (
                    <TableRow key={i.reference}>
                      <TableCell>
                        <Link className="font-mono underline" href={`/incidents/${i.reference}`}>
                          {i.reference}
                        </Link>
                      </TableCell>
                      <TableCell>{humanize(i.type)}</TableCell>
                      <TableCell>
                        <StatusBadge value={i.severity} />
                      </TableCell>
                      <TableCell>
                        <StatusBadge value={i.status} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {formatDateTime(i.opened_at)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}
    </>
  );
}
