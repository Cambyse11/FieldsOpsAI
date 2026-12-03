"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  Empty,
  FilterSelect,
  Loading,
  PageHeader,
  Pager,
  QueryError,
  StatusBadge,
} from "@/components/common";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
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
  incidentStatusSchema,
  incidentSummarySchema,
  incidentTypes,
  page,
  severitySchema,
} from "@/lib/api/schemas";
import { formatDateTime, humanize } from "@/lib/format";

const LIMIT = 25;

function Incidents() {
  const params = useSearchParams();
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [severity, setSeverity] = useState("");
  const [type, setType] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const filters = { status, severity, type, q: search.trim(), offset, limit: LIMIT };

  const incidents = useQuery({
    queryKey: ["incidents", filters],
    queryFn: () => api(`/incidents${query(filters)}`, page(incidentSummarySchema)),
    placeholderData: keepPreviousData,
  });

  const filter = (set: (v: string) => void) => (value: string) => {
    set(value);
    setOffset(0);
  };

  return (
    <>
      <PageHeader title="Incidents" description="Field incidents across all monitored sites." />
      <div className="mb-4 flex flex-wrap items-center gap-4">
        <Input
          className="w-64"
          aria-label="Search incidents"
          placeholder="Search reference or description"
          value={search}
          onChange={(e) => filter(setSearch)(e.target.value)}
        />
        <FilterSelect
          label="Status"
          value={status}
          options={incidentStatusSchema.options}
          onChange={filter(setStatus)}
        />
        <FilterSelect
          label="Severity"
          value={severity}
          options={severitySchema.options}
          onChange={filter(setSeverity)}
        />
        <FilterSelect
          label="Type"
          value={type}
          options={incidentTypes}
          onChange={filter(setType)}
        />
      </div>
      <Card>
        <CardContent>
          {incidents.isPending ? (
            <Loading rows={8} />
          ) : incidents.isError ? (
            <QueryError error={incidents.error} />
          ) : incidents.data.items.length === 0 ? (
            <Empty>No incident matches these filters.</Empty>
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Reference</TableHead>
                    <TableHead>Equipment</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Opened</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {incidents.data.items.map((i) => (
                    <TableRow key={i.reference}>
                      <TableCell>
                        <Link className="font-mono underline" href={`/incidents/${i.reference}`}>
                          {i.reference}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <Link className="underline" href={`/equipment/${i.equipment_tag}`}>
                          {i.equipment_tag}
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
              <Pager
                total={incidents.data.total}
                limit={LIMIT}
                offset={offset}
                onChange={setOffset}
              />
            </>
          )}
        </CardContent>
      </Card>
    </>
  );
}

export default function IncidentsPage() {
  return (
    <Suspense fallback={<Loading rows={8} />}>
      <Incidents />
    </Suspense>
  );
}
