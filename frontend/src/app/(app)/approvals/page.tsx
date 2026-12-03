"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Lock, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import {
  Empty,
  Field,
  Loading,
  PageHeader,
  Pager,
  QueryError,
  StatusBadge,
} from "@/components/common";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError, query } from "@/lib/api/client";
import {
  interventionDetailSchema,
  interventionSummarySchema,
  page,
  type ApprovalDenial,
  type InterventionSummary,
} from "@/lib/api/schemas";
import { formatDateTime, humanize } from "@/lib/format";

const LIMIT = 25;

const DENIAL_TEXT: Record<ApprovalDenial, string> = {
  missing_permission: "Your role cannot approve interventions.",
  risk_too_high_for_role: "This risk level needs an administrator's approval.",
  requester_cannot_approve: "You requested this intervention, so someone else must decide.",
};

function DecisionDialog({
  item,
  onClose,
}: {
  item: InterventionSummary | null;
  onClose: () => void;
}) {
  const client = useQueryClient();
  const [comment, setComment] = useState("");
  // One key per dialog opening: a retried click cannot record a second decision.
  const [idempotencyKey] = useState(() => crypto.randomUUID());
  const detail = useQuery({
    queryKey: ["intervention", item?.reference],
    queryFn: () => api(`/interventions/${item?.reference}`, interventionDetailSchema),
    enabled: Boolean(item),
  });
  const decide = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      api(`/interventions/${item?.reference}/${decision}`, interventionDetailSchema, {
        body: { comment: comment.trim() },
        headers: { "Idempotency-Key": idempotencyKey },
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["interventions"] });
      void client.invalidateQueries({ queryKey: ["total"] });
      onClose();
    },
  });
  const d = detail.data;
  const viewer = d?.viewer ?? item?.viewer;
  const valid = comment.trim().length >= 3;

  return (
    <Dialog open={Boolean(item)} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {item?.reference} — {item && humanize(item.action_type)}
          </DialogTitle>
          <DialogDescription>
            Review the agent&apos;s rationale before deciding. Execution is simulated in this demo.
          </DialogDescription>
        </DialogHeader>
        {detail.isPending ? (
          <Loading />
        ) : detail.isError ? (
          <QueryError error={detail.error} />
        ) : (
          d && (
            <div className="space-y-4 text-sm">
              <dl className="grid grid-cols-2 gap-3">
                <Field label="Incident">
                  <Link className="underline" href={`/incidents/${d.incident_reference}`}>
                    {d.incident_reference}
                  </Link>
                </Field>
                <Field label="Equipment">{d.equipment_tag}</Field>
                <Field label="Risk">
                  <StatusBadge value={d.risk_level} />
                </Field>
                <Field label="Status">
                  <StatusBadge value={d.status} />
                </Field>
                <Field label="Requested by">{d.requested_by}</Field>
                <Field label="Expires">{formatDateTime(d.expires_at)}</Field>
              </dl>
              <Field label="Rationale">
                <span className="whitespace-pre-line">{d.rationale}</span>
              </Field>
              {d.approval && (
                <Field label="Decision">
                  {humanize(d.approval.decision)} by {d.approval.decided_by} — {d.approval.comment}
                </Field>
              )}
            </div>
          )
        )}

        {viewer?.can_decide ? (
          <div className="space-y-2">
            <Label htmlFor="comment">Comment (required)</Label>
            <Textarea
              id="comment"
              value={comment}
              maxLength={2000}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Why you approve or reject"
            />
            {decide.isError && (
              <Alert variant="destructive" role="alert">
                <AlertDescription>
                  {decide.error instanceof ApiError ? decide.error.detail : "Decision failed."}
                </AlertDescription>
              </Alert>
            )}
            <DialogFooter>
              <Button
                variant="outline"
                disabled={!valid || decide.isPending}
                onClick={() => decide.mutate("reject")}
              >
                <X aria-hidden />
                Reject
              </Button>
              <Button
                disabled={!valid || decide.isPending}
                onClick={() => decide.mutate("approve")}
              >
                <Check aria-hidden />
                Approve
              </Button>
            </DialogFooter>
          </div>
        ) : (
          viewer?.reason && (
            <Alert>
              <Lock aria-hidden />
              <AlertTitle>You cannot decide on this intervention</AlertTitle>
              <AlertDescription>{DENIAL_TEXT[viewer.reason]}</AlertDescription>
            </Alert>
          )
        )}
      </DialogContent>
    </Dialog>
  );
}

export default function ApprovalsPage() {
  const [tab, setTab] = useState<"pending" | "all">("pending");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<InterventionSummary | null>(null);
  const filters = {
    status: tab === "pending" ? "PENDING_APPROVAL" : undefined,
    offset,
    limit: LIMIT,
  };
  const interventions = useQuery({
    queryKey: ["interventions", filters],
    queryFn: () => api(`/interventions${query(filters)}`, page(interventionSummarySchema)),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <PageHeader
        title="Approval center"
        description="Interventions proposed by the assistant or by engineers. Nothing runs without a human decision."
      />
      <Tabs
        value={tab}
        onValueChange={(v) => {
          setTab(v as "pending" | "all");
          setOffset(0);
        }}
        className="mb-4"
      >
        <TabsList>
          <TabsTrigger value="pending">Pending</TabsTrigger>
          <TabsTrigger value="all">All</TabsTrigger>
        </TabsList>
      </Tabs>
      <Card>
        <CardContent>
          {interventions.isPending ? (
            <Loading rows={6} />
          ) : interventions.isError ? (
            <QueryError error={interventions.error} />
          ) : interventions.data.items.length === 0 ? (
            <Empty>Nothing here.</Empty>
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Reference</TableHead>
                    <TableHead>Action</TableHead>
                    <TableHead>Equipment</TableHead>
                    <TableHead>Risk</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Requested</TableHead>
                    <TableHead />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {interventions.data.items.map((i) => (
                    <TableRow key={i.reference} data-testid={`intervention-${i.reference}`}>
                      <TableCell className="font-mono">{i.reference}</TableCell>
                      <TableCell>{humanize(i.action_type)}</TableCell>
                      <TableCell>{i.equipment_tag}</TableCell>
                      <TableCell>
                        <StatusBadge value={i.risk_level} />
                      </TableCell>
                      <TableCell>
                        <StatusBadge value={i.status} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {formatDateTime(i.requested_at)}
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          size="sm"
                          variant={i.viewer?.can_decide ? "default" : "outline"}
                          onClick={() => setSelected(i)}
                        >
                          {i.viewer?.can_decide ? "Review" : "View"}
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <Pager
                total={interventions.data.total}
                limit={LIMIT}
                offset={offset}
                onChange={setOffset}
              />
            </>
          )}
        </CardContent>
      </Card>
      {selected && (
        <DecisionDialog
          key={selected.reference}
          item={selected}
          onClose={() => setSelected(null)}
        />
      )}
    </>
  );
}
