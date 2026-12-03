"use client";

import { AlertTriangle, Lock } from "lucide-react";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/client";
import { humanize } from "@/lib/format";
import { cn } from "@/lib/utils";

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="text-muted-foreground mt-1 text-sm">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function QueryError({ error }: { error: unknown }) {
  const forbidden = error instanceof ApiError && error.status === 403;
  return (
    <Alert variant={forbidden ? "default" : "destructive"} role="alert">
      {forbidden ? <Lock aria-hidden /> : <AlertTriangle aria-hidden />}
      <AlertTitle>{forbidden ? "Not available for your role" : "Could not load data"}</AlertTitle>
      <AlertDescription>
        {error instanceof ApiError ? error.detail : "Unexpected error."}
      </AlertDescription>
    </Alert>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-2" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  );
}

export function Forbidden({ what }: { what: string }) {
  return (
    <Alert role="alert">
      <Lock aria-hidden />
      <AlertTitle>Not available for your role</AlertTitle>
      <AlertDescription>{what}</AlertDescription>
    </Alert>
  );
}

type Tone = "neutral" | "info" | "success" | "warning" | "danger";

const TONES: Record<Tone, string> = {
  neutral: "border-border bg-muted text-muted-foreground",
  info: "border-transparent bg-primary/10 text-primary",
  success: "border-transparent bg-success/15 text-success",
  warning: "border-transparent bg-warning/20 text-warning-foreground",
  danger: "border-transparent bg-destructive/10 text-destructive",
};

const TONE_BY_VALUE: Record<string, Tone> = {
  // severity / risk
  LOW: "neutral",
  MEDIUM: "warning",
  HIGH: "danger",
  CRITICAL: "danger",
  // equipment
  OPERATIONAL: "success",
  DEGRADED: "warning",
  OFFLINE: "danger",
  MAINTENANCE: "info",
  DECOMMISSIONED: "neutral",
  // incidents
  OPEN: "danger",
  INVESTIGATING: "warning",
  RESOLVED: "success",
  CLOSED: "neutral",
  // interventions
  DRAFT: "neutral",
  PENDING_APPROVAL: "warning",
  APPROVED: "info",
  REJECTED: "neutral",
  EXPIRED: "neutral",
  EXECUTING: "info",
  EXECUTED: "success",
  FAILED: "danger",
  // agent runs and outcomes
  RUNNING: "info",
  WAITING_INPUT: "warning",
  WAITING_APPROVAL: "warning",
  COMPLETED: "success",
  DIAGNOSED: "success",
  ANSWERED: "success",
  INSUFFICIENT_EVIDENCE: "warning",
  NEEDS_INFORMATION: "warning",
  OUT_OF_SCOPE: "neutral",
  // confidence
  INSUFFICIENT: "neutral",
};

/** One badge for every enum-like status, colored from the design tokens. */
export function StatusBadge({
  value,
  label,
  className,
}: {
  value: string;
  label?: string;
  className?: string;
}) {
  const tone = TONE_BY_VALUE[value] ?? "neutral";
  return (
    <Badge variant="outline" className={cn(TONES[tone], className)}>
      {label ?? humanize(value)}
    </Badge>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-muted-foreground text-xs font-medium tracking-wide uppercase">{label}</dt>
      <dd className="mt-1 text-sm">{children}</dd>
    </div>
  );
}

/** Offset pagination controls for `Page<T>` responses. */
export function Pager({
  total,
  limit,
  offset,
  onChange,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit) return null;
  const end = Math.min(offset + limit, total);
  return (
    <div className="text-muted-foreground mt-4 flex items-center justify-between text-sm">
      <span>
        {offset + 1}–{end} of {total}
      </span>
      <div className="flex gap-2">
        <button
          type="button"
          className="rounded-md border px-3 py-1 disabled:opacity-50"
          disabled={offset === 0}
          onClick={() => onChange(Math.max(0, offset - limit))}
        >
          Previous
        </button>
        <button
          type="button"
          className="rounded-md border px-3 py-1 disabled:opacity-50"
          disabled={end >= total}
          onClick={() => onChange(offset + limit)}
        >
          Next
        </button>
      </div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-muted-foreground py-8 text-center text-sm">{children}</p>;
}

/** Plain labelled select for list filters (native control: keyboard and test friendly). */
export function FilterSelect({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: readonly string[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <select
        className="bg-background h-9 rounded-md border px-2 text-sm"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">All</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {humanize(option)}
          </option>
        ))}
      </select>
    </label>
  );
}
