/**
 * Runtime-validated shapes of the backend responses the UI uses (subset of the OpenAPI
 * contract served at /api/docs). Validation failures surface as errors instead of
 * rendering half-understood data.
 */
import { z } from "zod";

export const page = <T extends z.ZodType>(item: T) =>
  z.object({ items: z.array(item), total: z.number(), limit: z.number(), offset: z.number() });
export type Page<T> = { items: T[]; total: number; limit: number; offset: number };

// -- auth ----------------------------------------------------------------------------------
export const roleSchema = z.enum(["TECHNICIAN", "ENGINEER", "ADMIN"]);
export const sessionSchema = z.object({
  user: z.object({
    id: z.string(),
    email: z.string(),
    full_name: z.string(),
    role: roleSchema,
    clearance: z.enum(["INTERNAL", "RESTRICTED"]),
  }),
  permissions: z.array(z.string()),
});
export type Session = z.infer<typeof sessionSchema>;

export const apiTokenSchema = z.object({
  id: z.string(),
  name: z.string(),
  created_at: z.string(),
  expires_at: z.string().nullable(),
  last_used_at: z.string().nullable(),
  revoked_at: z.string().nullable(),
});
export const issuedTokenSchema = apiTokenSchema.extend({ token: z.string() });
export type ApiToken = z.infer<typeof apiTokenSchema>;

// -- equipment -----------------------------------------------------------------------------
export const equipmentStatusSchema = z.enum([
  "OPERATIONAL",
  "DEGRADED",
  "OFFLINE",
  "MAINTENANCE",
  "DECOMMISSIONED",
]);
export type EquipmentStatus = z.infer<typeof equipmentStatusSchema>;
export const equipmentSummarySchema = z.object({
  tag: z.string(),
  model_code: z.string(),
  model_name: z.string(),
  category: z.string(),
  site_code: z.string(),
  site_name: z.string(),
  status: equipmentStatusSchema,
  last_seen_at: z.string().nullable(),
});
export type EquipmentSummary = z.infer<typeof equipmentSummarySchema>;
export const equipmentDetailSchema = equipmentSummarySchema.extend({
  manufacturer: z.string(),
  firmware_version: z.string(),
  firmware_updated_at: z.string(),
  installed_at: z.string(),
  powered_by_tag: z.string().nullable(),
  connected_via_tag: z.string().nullable(),
  downstream_tags: z.array(z.string()),
});
export type EquipmentDetail = z.infer<typeof equipmentDetailSchema>;
export const telemetrySchema = z.object({
  equipment_tag: z.string(),
  from_time: z.string(),
  to_time: z.string(),
  points: z.array(z.object({ recorded_at: z.string(), metric: z.string(), value: z.number() })),
});
export type Telemetry = z.infer<typeof telemetrySchema>;

// -- incidents -----------------------------------------------------------------------------
export const severitySchema = z.enum(["LOW", "MEDIUM", "HIGH", "CRITICAL"]);
export const incidentStatusSchema = z.enum(["OPEN", "INVESTIGATING", "RESOLVED", "CLOSED"]);
export const incidentTypes = [
  "COMMUNICATION_FAILURE",
  "BATTERY_FAILURE",
  "SENSOR_MALFUNCTION",
  "ABNORMAL_MEASUREMENT",
  "POWER_INTERRUPTION",
  "DATA_ACQUISITION_FAILURE",
] as const;
export const incidentSummarySchema = z.object({
  reference: z.string(),
  equipment_tag: z.string(),
  type: z.enum(incidentTypes),
  severity: severitySchema,
  status: incidentStatusSchema,
  opened_at: z.string(),
  resolved_at: z.string().nullable(),
});
export type IncidentSummary = z.infer<typeof incidentSummarySchema>;
export const incidentDetailSchema = incidentSummarySchema.extend({
  description: z.string(),
  root_cause: z.string().nullable(),
  resolution: z.string().nullable(),
  reported_by: z.string(),
});
export type IncidentDetail = z.infer<typeof incidentDetailSchema>;

// -- interventions -------------------------------------------------------------------------
export const riskSchema = z.enum(["LOW", "MEDIUM", "HIGH"]);
export const interventionStatusSchema = z.enum([
  "DRAFT",
  "PENDING_APPROVAL",
  "APPROVED",
  "REJECTED",
  "EXPIRED",
  "EXECUTING",
  "EXECUTED",
  "FAILED",
]);
export const approvalDenialSchema = z.enum([
  "missing_permission",
  "risk_too_high_for_role",
  "requester_cannot_approve",
]);
export type ApprovalDenial = z.infer<typeof approvalDenialSchema>;
export const interventionSummarySchema = z.object({
  reference: z.string(),
  incident_reference: z.string(),
  equipment_tag: z.string(),
  action_type: z.string(),
  risk_level: riskSchema,
  status: interventionStatusSchema,
  requested_at: z.string(),
  requested_by_id: z.string(),
  viewer: z
    .object({ can_decide: z.boolean(), reason: approvalDenialSchema.nullable() })
    .nullable()
    .optional(),
});
export type InterventionSummary = z.infer<typeof interventionSummarySchema>;
export const interventionDetailSchema = interventionSummarySchema.extend({
  rationale: z.string(),
  requested_by: z.string(),
  expires_at: z.string().nullable(),
  executed_at: z.string().nullable(),
  approval: z
    .object({
      decided_by: z.string(),
      decision: z.enum(["APPROVED", "REJECTED"]),
      comment: z.string(),
      decided_at: z.string(),
    })
    .nullable(),
  agent_run_id: z.string().nullable().optional(),
  execution_result: z.record(z.string(), z.unknown()).nullable().optional(),
});
export type InterventionDetail = z.infer<typeof interventionDetailSchema>;

// -- documents & search --------------------------------------------------------------------
export const documentSummarySchema = z.object({
  id: z.string(),
  reference: z.string(),
  title: z.string(),
  doc_type: z.string(),
  classification: z.enum(["INTERNAL", "RESTRICTED"]),
  model_codes: z.array(z.string()),
  active_version: z.number().nullable(),
  archived: z.boolean(),
  updated_at: z.string(),
});
export type DocumentSummary = z.infer<typeof documentSummarySchema>;
export const citationSchema = z.object({
  document_id: z.string(),
  document_reference: z.string(),
  document_title: z.string(),
  version_number: z.number(),
  page_number: z.number().nullable(),
  section: z.string(),
});
export type Citation = z.infer<typeof citationSchema>;
export const searchResponseSchema = z.object({
  query: z.string(),
  mode: z.string(),
  embedding_model: z.string(),
  reranker_model: z.string().nullable(),
  hits: z.array(
    z.object({
      chunk_id: z.string(),
      rank: z.number(),
      content: z.string(),
      citation: citationSchema,
      doc_type: z.string(),
      dense_rank: z.number().nullable(),
      keyword_rank: z.number().nullable(),
      fused_score: z.number().nullable(),
      rerank_score: z.number().nullable(),
    }),
  ),
});
export type SearchResponse = z.infer<typeof searchResponseSchema>;

// -- agent ---------------------------------------------------------------------------------
export const runStatusSchema = z.enum([
  "RUNNING",
  "WAITING_INPUT",
  "WAITING_APPROVAL",
  "COMPLETED",
  "FAILED",
]);
export type RunStatus = z.infer<typeof runStatusSchema>;

const criterionSchema = z.object({
  code: z.string(),
  label: z.string(),
  met: z.boolean(),
  source: z.string(),
  detail: z.string(),
});
export const reportSchema = z.object({
  outcome: z.string(),
  summary: z.string(),
  equipment: z
    .object({
      tag: z.string(),
      model_code: z.string(),
      model_name: z.string(),
      site_code: z.string(),
      status: z.string(),
    })
    .nullable()
    .optional(),
  probable_causes: z.array(
    z.object({
      title: z.string(),
      confidence: z.string(),
      criteria: z.array(criterionSchema),
      supporting_evidence_ids: z.array(z.string()),
      contradicting_evidence_ids: z.array(z.string()).default([]),
    }),
  ),
  retrieved_evidence: z.array(
    z.object({
      id: z.string(),
      kind: z.string(),
      title: z.string(),
      source: z.record(z.string(), z.unknown()),
    }),
  ),
  model_interpretation: z.array(z.string()),
  unsupported_or_missing: z.array(z.string()),
  documentation_refs: z.array(z.record(z.string(), z.unknown())),
  historical_incidents: z.array(z.record(z.string(), z.unknown())),
  recommended_actions: z.array(z.string()),
  proposed_intervention: z
    .object({
      action_type: z.string(),
      risk_level: z.string(),
      rationale: z.string(),
      evidence_ids: z.array(z.string()),
      intervention_reference: z.string().nullable().optional(),
    })
    .nullable()
    .optional(),
  approval: z
    .object({
      intervention_reference: z.string(),
      status: z.string(),
      decided_by: z.string().nullable().optional(),
      comment: z.string().nullable().optional(),
    })
    .nullable()
    .optional(),
  execution: z
    .object({
      intervention_reference: z.string(),
      status: z.string(),
      detail: z.string(),
      simulated: z.boolean(),
      executed_at: z.string().nullable().optional(),
    })
    .nullable()
    .optional(),
  errors: z.array(z.string()),
  generated_by: z.string(),
});
export type Report = z.infer<typeof reportSchema>;

export const runSummarySchema = z.object({
  id: z.string(),
  conversation_id: z.string().nullable(),
  status: runStatusSchema,
  outcome: z.string().nullable(),
  request: z.string(),
  incident_reference: z.string().nullable(),
  provider: z.string(),
  started_at: z.string(),
  completed_at: z.string().nullable(),
});
export const runListItemSchema = runSummarySchema.extend({
  user_email: z.string(),
  input_tokens: z.number(),
  output_tokens: z.number(),
  estimated_cost_usd: z.number().nullable(),
  active_ms: z.number(),
});
export type RunListItem = z.infer<typeof runListItemSchema>;
export const runDetailSchema = runSummarySchema.extend({
  pending: z.record(z.string(), z.unknown()).nullable(),
  report: reportSchema.nullable(),
  error: z.string().nullable(),
  prompt_version: z.string().nullable(),
  input_tokens: z.number(),
  output_tokens: z.number(),
  estimated_cost_usd: z.number().nullable(),
  active_ms: z.number(),
  executing: z.boolean(),
  steps: z.array(
    z.object({
      sequence: z.number(),
      node: z.string(),
      details: z.record(z.string(), z.unknown()),
      created_at: z.string(),
    }),
  ),
});
export type RunDetail = z.infer<typeof runDetailSchema>;

export const conversationSchema = z.object({
  id: z.string(),
  title: z.string(),
  created_at: z.string(),
  updated_at: z.string(),
});

// -- observability -------------------------------------------------------------------------
const percentilesSchema = z.object({
  count: z.number(),
  p50_ms: z.number().nullable(),
  p95_ms: z.number().nullable(),
});
export const runMetricsSchema = z.object({
  data_origin: z.string(),
  window_days: z.number(),
  since: z.string(),
  runs: z.number(),
  by_status: z.record(z.string(), z.number()),
  by_outcome: z.record(z.string(), z.number()),
  by_provider: z.record(z.string(), z.number()),
  input_tokens: z.number(),
  output_tokens: z.number(),
  priced_runs: z.number(),
  estimated_cost_usd: z.number().nullable(),
  run_active_time: percentilesSchema,
  model_call_latency: percentilesSchema,
  tool_calls: z.number(),
  tool_failure_rate: z.number().nullable(),
  tools: z.array(
    z.object({
      tool: z.string(),
      calls: z.number(),
      failures: z.number(),
      failure_rate: z.number(),
      p95_ms: z.number().nullable(),
    }),
  ),
  approvals: z.object({
    proposed: z.number(),
    approved: z.number(),
    rejected: z.number(),
    expired: z.number(),
    pending: z.number(),
    executed: z.number(),
    approval_rate: z.number().nullable(),
  }),
});
export type RunMetrics = z.infer<typeof runMetricsSchema>;
