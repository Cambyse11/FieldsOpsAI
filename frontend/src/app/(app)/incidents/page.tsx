"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";

import {
  Empty,
  FilterSelect,
  Loading,
  PageHeader,
  Pager,
  QueryError,
  StatusBadge,
} from "@/components/common";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError, query } from "@/lib/api/client";
import {
  incidentStatusSchema,
  incidentSummarySchema,
  incidentTypes,
  page,
  severitySchema,
} from "@/lib/api/schemas";
import { formatDateTime, humanize } from "@/lib/format";
import { useSession } from "@/lib/session";

const LIMIT = 25;
const SELECT = "bg-background h-9 w-full rounded-md border px-2 text-sm";

/** Reports a new incident (POST /incidents), then opens it for diagnosis. */
function ReportIncidentDialog() {
  const client = useQueryClient();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const report = useMutation({
    mutationFn: (body: Record<string, string>) =>
      api("/incidents", incidentSummarySchema, { body }),
    onSuccess: (incident) => {
      setOpen(false);
      void client.invalidateQueries({ queryKey: ["incidents"] });
      router.push(`/incidents/${incident.reference}`);
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    report.mutate({
      equipment_tag: String(form.get("equipment_tag")).trim().toUpperCase(),
      type: String(form.get("type")),
      severity: String(form.get("severity")),
      description: String(form.get("description")).trim(),
    });
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <Plus aria-hidden />
          Report incident
        </Button>
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Report an incident</DialogTitle>
            <DialogDescription>
              Describe what you observe. You can then ask the assistant to diagnose it.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2">
            <Label htmlFor="equipment_tag">Equipment tag</Label>
            <Input
              id="equipment_tag"
              name="equipment_tag"
              required
              placeholder="EQ-104"
              pattern="[Ee][Qq]-[0-9]{3,5}"
              title="Equipment tag, for example EQ-104"
            />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-2">
              <Label htmlFor="type">Type</Label>
              <select id="type" name="type" className={SELECT} defaultValue="COMMUNICATION_FAILURE">
                {incidentTypes.map((t) => (
                  <option key={t} value={t}>
                    {humanize(t)}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="severity">Severity</Label>
              <select id="severity" name="severity" className={SELECT} defaultValue="MEDIUM">
                {severitySchema.options.map((s) => (
                  <option key={s} value={s}>
                    {humanize(s)}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="space-y-2">
            <Label htmlFor="description">Description</Label>
            <Textarea
              id="description"
              name="description"
              required
              minLength={10}
              maxLength={4000}
              rows={4}
            />
          </div>
          {report.isError && (
            <Alert variant="destructive" role="alert">
              <AlertDescription>
                {report.error instanceof ApiError
                  ? report.error.detail
                  : "Could not report the incident."}
              </AlertDescription>
            </Alert>
          )}
          <DialogFooter>
            <Button type="submit" disabled={report.isPending}>
              {report.isPending ? "Reporting…" : "Report"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Incidents() {
  const { can } = useSession();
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
      <PageHeader
        title="Incidents"
        description="Field incidents across all monitored sites."
        actions={can("incidents:create") ? <ReportIncidentDialog /> : null}
      />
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
