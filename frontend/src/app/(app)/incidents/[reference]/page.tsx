"use client";

import { useQuery } from "@tanstack/react-query";
import { Stethoscope } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { RunConsole } from "@/components/agent/run-console";
import { Field, Loading, PageHeader, QueryError, StatusBadge } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { useAgentRun } from "@/lib/agent";
import { api } from "@/lib/api/client";
import { incidentDetailSchema } from "@/lib/api/schemas";
import { formatDateTime, humanize } from "@/lib/format";
import { useSession } from "@/lib/session";

export default function IncidentPage() {
  const { reference } = useParams<{ reference: string }>();
  const { can } = useSession();
  const [note, setNote] = useState("");
  const run = useAgentRun();
  const incident = useQuery({
    queryKey: ["incident", reference],
    queryFn: () => api(`/incidents/${encodeURIComponent(reference)}`, incidentDetailSchema),
  });

  if (incident.isPending) return <Loading rows={6} />;
  if (incident.isError) return <QueryError error={incident.error} />;
  const i = incident.data;
  const busy = run.state.phase === "streaming";

  return (
    <>
      <PageHeader
        title={i.reference}
        description={`${humanize(i.type)} on ${i.equipment_tag}`}
        actions={
          <>
            <StatusBadge value={i.severity} />
            <StatusBadge value={i.status} />
          </>
        }
      />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base">Description</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <p className="whitespace-pre-line">{i.description}</p>
            {i.root_cause && (
              <Field label="Root cause">
                <span className="whitespace-pre-line">{i.root_cause}</span>
              </Field>
            )}
            {i.resolution && (
              <Field label="Resolution">
                <span className="whitespace-pre-line">{i.resolution}</span>
              </Field>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-6">
            <dl className="space-y-3">
              <Field label="Equipment">
                <Link className="underline" href={`/equipment/${i.equipment_tag}`}>
                  {i.equipment_tag}
                </Link>
              </Field>
              <Field label="Opened">{formatDateTime(i.opened_at)}</Field>
              <Field label="Resolved">{formatDateTime(i.resolved_at)}</Field>
              <Field label="Reported by">{i.reported_by}</Field>
            </dl>
          </CardContent>
        </Card>
      </div>

      {can("agent:run") && (
        <Card className="mt-6">
          <CardHeader>
            <CardTitle className="text-base">AI diagnosis</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-muted-foreground text-sm">
              The assistant gathers equipment data, telemetry, documentation and similar resolved
              incidents, then reports probable causes with their evidence. Any intervention it
              proposes waits for human approval.
            </p>
            <Textarea
              aria-label="Note for the assistant (optional)"
              placeholder="Optional note, e.g. what you observed on site"
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
            <Button
              disabled={busy}
              onClick={() =>
                run.start(`/incidents/${encodeURIComponent(i.reference)}/diagnose`, {
                  note: note.trim() || null,
                })
              }
            >
              <Stethoscope aria-hidden />
              {busy ? "Diagnosing…" : "Diagnose with AI"}
            </Button>
          </CardContent>
        </Card>
      )}

      <div className="mt-6">
        <RunConsole state={run.state} onAnswer={run.answer} onReload={run.load} />
      </div>
    </>
  );
}
