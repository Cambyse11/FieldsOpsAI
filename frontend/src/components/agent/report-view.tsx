"use client";

import { CheckCircle2, CircleSlash, FileText, History, Wrench } from "lucide-react";
import Link from "next/link";

import { StatusBadge } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Report } from "@/lib/api/schemas";
import { humanize } from "@/lib/format";

function citation(ref: Record<string, unknown>): string {
  const page = ref.page_number ? `, p. ${String(ref.page_number)}` : "";
  return `${String(ref.document_reference)} v${String(ref.version_number)} — ${String(
    ref.document_title,
  )} — ${String(ref.section)}${page}`;
}

function EvidenceIds({ ids }: { ids: string[] }) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      {ids.map((id) => (
        <Badge key={id} variant="outline" className="font-mono text-[11px]">
          {id}
        </Badge>
      ))}
    </span>
  );
}

function Section({
  title,
  icon: Icon,
  children,
}: {
  title: string;
  icon?: typeof FileText;
  children: React.ReactNode;
}) {
  return (
    <section className="space-y-2">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        {Icon && <Icon className="text-muted-foreground size-4" aria-hidden />}
        {title}
      </h3>
      {children}
    </section>
  );
}

/** The final diagnostic report: every claim shown with the evidence it rests on. */
export function ReportView({ report }: { report: Report }) {
  return (
    <Card data-testid="report">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="text-base">Diagnostic report</CardTitle>
        <div className="flex items-center gap-2">
          <StatusBadge value={report.outcome} />
          <span className="text-muted-foreground text-xs">by {report.generated_by}</span>
        </div>
      </CardHeader>
      <CardContent className="space-y-5 text-sm">
        <p className="leading-relaxed whitespace-pre-line">{report.summary}</p>

        {report.probable_causes.length > 0 && (
          <Section title="Probable causes">
            <ol className="space-y-3">
              {report.probable_causes.map((cause) => (
                <li key={cause.title} className="rounded-md border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{cause.title}</span>
                    <StatusBadge
                      value={cause.confidence}
                      label={`${humanize(cause.confidence)} confidence`}
                    />
                  </div>
                  <div className="text-muted-foreground mt-2 text-xs">
                    Supported by <EvidenceIds ids={cause.supporting_evidence_ids} />
                  </div>
                  <ul className="mt-3 grid gap-1 sm:grid-cols-2" aria-label="Confidence criteria">
                    {cause.criteria.map((c) => (
                      <li key={c.code} className="flex items-start gap-2 text-xs" title={c.detail}>
                        {c.met ? (
                          <CheckCircle2 className="text-success mt-0.5 size-3.5" aria-label="met" />
                        ) : (
                          <CircleSlash
                            className="text-muted-foreground mt-0.5 size-3.5"
                            aria-label="not met"
                          />
                        )}
                        <span>
                          <span className="font-mono">{c.code}</span> {c.label}
                          <span className="text-muted-foreground"> ({c.source.toLowerCase()})</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ol>
          </Section>
        )}

        {report.documentation_refs.length > 0 && (
          <Section title="Documentation cited" icon={FileText}>
            <ul className="space-y-1">
              {report.documentation_refs.map((ref) => (
                <li key={String(ref.id)} className="flex gap-2">
                  <Badge variant="outline" className="font-mono text-[11px]">
                    {String(ref.id)}
                  </Badge>
                  <span>{citation(ref)}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {report.historical_incidents.length > 0 && (
          <Section title="Similar resolved incidents" icon={History}>
            <ul className="space-y-1">
              {report.historical_incidents.map((ref) => (
                <li key={String(ref.id)} className="flex gap-2">
                  <Badge variant="outline" className="font-mono text-[11px]">
                    {String(ref.id)}
                  </Badge>
                  <Link className="underline" href={`/incidents/${String(ref.reference)}`}>
                    {String(ref.reference)}
                  </Link>
                  <span className="text-muted-foreground">on {String(ref.tag)}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {report.recommended_actions.length > 0 && (
          <Section title="Recommended steps" icon={Wrench}>
            <ul className="list-disc space-y-1 pl-5">
              {report.recommended_actions.map((action) => (
                <li key={action}>{action}</li>
              ))}
            </ul>
          </Section>
        )}

        {report.proposed_intervention && (
          <Section title="Proposed intervention">
            <div className="rounded-md border p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">
                  {humanize(report.proposed_intervention.action_type)}
                </span>
                <StatusBadge
                  value={report.proposed_intervention.risk_level}
                  label={`${humanize(report.proposed_intervention.risk_level)} risk`}
                />
                {report.proposed_intervention.intervention_reference && (
                  <span className="font-mono text-xs">
                    {report.proposed_intervention.intervention_reference}
                  </span>
                )}
              </div>
              <p className="text-muted-foreground mt-2">{report.proposed_intervention.rationale}</p>
            </div>
          </Section>
        )}

        {(report.approval || report.execution) && (
          <Section title="Approval and execution">
            <dl className="space-y-1">
              {report.approval && (
                <div className="flex flex-wrap items-center gap-2">
                  <dt>Decision:</dt>
                  <dd className="flex items-center gap-2">
                    <StatusBadge value={report.approval.status} />
                    {report.approval.decided_by && <span>by {report.approval.decided_by}</span>}
                  </dd>
                </div>
              )}
              {report.execution && (
                <div className="flex flex-wrap items-center gap-2" data-testid="execution">
                  <dt>Execution:</dt>
                  <dd className="flex items-center gap-2">
                    <StatusBadge value={report.execution.status} />
                    {report.execution.simulated && <Badge variant="outline">simulated</Badge>}
                    <span className="text-muted-foreground">{report.execution.detail}</span>
                  </dd>
                </div>
              )}
            </dl>
          </Section>
        )}

        {report.unsupported_or_missing.length > 0 && (
          <Section title="Not supported by evidence / missing">
            <ul className="text-muted-foreground list-disc space-y-1 pl-5">
              {report.unsupported_or_missing.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </Section>
        )}

        {report.retrieved_evidence.length > 0 && (
          <details className="rounded-md border p-3">
            <summary className="cursor-pointer text-sm font-medium">
              All retrieved evidence ({report.retrieved_evidence.length})
            </summary>
            <ul className="mt-2 space-y-1">
              {report.retrieved_evidence.map((e) => (
                <li key={e.id} className="flex gap-2">
                  <Badge variant="outline" className="font-mono text-[11px]">
                    {e.id}
                  </Badge>
                  <span>{e.title}</span>
                </li>
              ))}
            </ul>
          </details>
        )}

        {report.errors.length > 0 && (
          <Section title="Errors during the run">
            <ul className="text-destructive list-disc space-y-1 pl-5">
              {report.errors.map((error) => (
                <li key={error}>{error}</li>
              ))}
            </ul>
          </Section>
        )}
      </CardContent>
    </Card>
  );
}
