"""Tools shared by the agent and the MCP server.

Read tools (offered to the model during analysis) return evidence items; their text is
untrusted and is wrapped as data in prompts. Write tools are called by graph nodes only,
never chosen by the model, and act through the same services and checks as the HTTP API.
Two tools exist for MCP clients only (`agent_visible=False`): `get_intervention` and
`prepare_intervention_request`, which creates a draft awaiting human approval.
"""

import re
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from fieldops.ai.agent.state import EvidenceItem, EvidenceKind
from fieldops.ai.agent.telemetry import DEFAULT_WINDOW, summarize
from fieldops.ai.tools.registry import ToolContext, ToolOutput, ToolRegistry, ToolSpec
from fieldops.auth.permissions import Clearance, Permission
from fieldops.core.errors import NotFoundError
from fieldops.modules.audit.models import ActorType
from fieldops.modules.documents.models import Document
from fieldops.modules.documents.search import SearchFilters, search
from fieldops.modules.equipment import service as equipment_service
from fieldops.modules.equipment.models import Equipment, EquipmentModel, TelemetryReading
from fieldops.modules.incidents.enums import IncidentStatus
from fieldops.modules.incidents.models import Incident
from fieldops.modules.interventions import service as intervention_service
from fieldops.modules.interventions.enums import ActionType
from fieldops.modules.interventions.schemas import InterventionCreate
from fieldops.modules.users.models import User

TAG = r"^EQ-\d{3,6}$"
INCIDENT_REF = r"^INC-\d{4}-\d{4,6}$"
INTERVENTION_REF = r"^INT-\d{4}-\d{4,6}$"
MAX_EXCERPT_CHARS = 1200
_WORD = re.compile(r"[a-z0-9]+")


# -- read tools ----------------------------------------------------------------------------
class EquipmentArgs(BaseModel):
    tag: str = Field(pattern=TAG)


async def get_equipment(ctx: ToolContext, args: EquipmentArgs) -> ToolOutput:
    async with ctx.session_factory() as session:
        detail = await equipment_service.get_detail(session, args.tag)
        upstream: dict[str, Any] = {}
        for role, tag in (
            ("powered_by", detail.powered_by_tag),
            ("connected_via", detail.connected_via_tag),
        ):
            if tag:
                other = await equipment_service.get_detail(session, tag)
                upstream[role] = {
                    "tag": tag,
                    "status": other.status.value,
                    "last_seen_at": other.last_seen_at.isoformat() if other.last_seen_at else None,
                }
    facts = {
        "tag": detail.tag,
        "model_code": detail.model_code,
        "status": detail.status.value,
        "firmware_version": detail.firmware_version,
        "firmware_updated_at": detail.firmware_updated_at.isoformat(),
        "last_seen_at": detail.last_seen_at.isoformat() if detail.last_seen_at else None,
        "upstream": upstream,
        "downstream_tags": detail.downstream_tags,
    }
    lines = [
        f"{detail.tag}: {detail.model_name} ({detail.model_code}) by {detail.manufacturer}, "
        f"site {detail.site_code}, status {detail.status.value}",
        f"Firmware {detail.firmware_version}, "
        f"updated {detail.firmware_updated_at:%Y-%m-%d %H:%M} UTC",
        f"Last seen: {detail.last_seen_at:%Y-%m-%d %H:%M} UTC"
        if detail.last_seen_at
        else "Last seen: never",
    ]
    for role, info in upstream.items():
        lines.append(
            f"{role.replace('_', ' ')} {info['tag']}: status {info['status']}, "
            f"last seen {info['last_seen_at'] or 'never'}"
        )
    if detail.downstream_tags:
        lines.append("Downstream devices: " + ", ".join(detail.downstream_tags))
    item = EvidenceItem(
        id="",
        kind=EvidenceKind.EQUIPMENT,
        title=f"Equipment record {detail.tag}",
        content="\n".join(lines),
        source={"type": "equipment", "tag": detail.tag},
        facts=facts,
    )
    return ToolOutput(data=facts, evidence=[item])


class TelemetryArgs(BaseModel):
    tag: str = Field(pattern=TAG)
    hours: int = Field(default=int(DEFAULT_WINDOW.total_seconds() // 3600), ge=24, le=24 * 14)


async def get_telemetry_window(ctx: ToolContext, args: TelemetryArgs) -> ToolOutput:
    now = ctx.clock()
    async with ctx.session_factory() as session:
        equipment = await equipment_service.get_by_tag(session, args.tag)
        known_metrics = list(
            await session.scalars(
                select(TelemetryReading.metric)
                .where(TelemetryReading.equipment_id == equipment.id)
                .distinct()
                .order_by(TelemetryReading.metric)
            )
        )
        rows = await session.execute(
            select(TelemetryReading.recorded_at, TelemetryReading.metric, TelemetryReading.value)
            .where(
                TelemetryReading.equipment_id == equipment.id,
                TelemetryReading.recorded_at >= now - timedelta(hours=args.hours),
            )
            .order_by(TelemetryReading.recorded_at)
        )
        points = [(r.recorded_at, r.metric, r.value) for r in rows]
    summaries = summarize(points, now, known_metrics)
    observed: dict[str, list[str]] = {m: ["STOPS"] for m in known_metrics}
    lines = [f"Window: last {args.hours} h up to {now:%Y-%m-%d %H:%M} UTC, hourly readings."]
    for s in summaries:
        observed[s.metric] = sorted(p.value for p in s.observed)
        patterns = ", ".join(observed[s.metric]) or "none"
        lines.append(
            f"{s.metric}: {s.count} readings, first {s.first:g}, last {s.last:g} at "
            f"{s.last_at:%Y-%m-%d %H:%M}, min {s.minimum:g}, max {s.maximum:g}; "
            f"detected patterns: {patterns}"
        )
    for metric in known_metrics:
        if metric not in {s.metric for s in summaries}:
            lines.append(f"{metric}: no readings in the window; detected patterns: STOPS")
    facts = {"tag": args.tag, "hours": args.hours, "observed": observed}
    item = EvidenceItem(
        id="",
        kind=EvidenceKind.TELEMETRY,
        title=f"Telemetry {args.tag}, last {args.hours} h (patterns detected by code)",
        content="\n".join(lines),
        source={"type": "telemetry", "tag": args.tag, "hours": args.hours},
        facts=facts,
    )
    return ToolOutput(data=facts, evidence=[item])


class DocumentSearchArgs(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    model_code: str | None = Field(default=None, max_length=40)
    top_k: int = Field(default=5, ge=1, le=8)


async def search_documents(ctx: ToolContext, args: DocumentSearchArgs) -> ToolOutput:
    filters = SearchFilters(clearance=Clearance(ctx.user.clearance), model_code=args.model_code)
    async with ctx.session_factory() as session:
        hits = await search(
            session,
            args.query,
            filters,
            embedder=ctx.embedder,
            reranker=ctx.reranker,
            top_k=args.top_k,
        )
        document_ids = {h.citation.document_id for h in hits}
        rows = await session.execute(
            select(Document.id, Document.model_codes).where(Document.id.in_(document_ids))
        )
        model_codes = {document_id: codes for document_id, codes in rows}
    evidence = []
    for hit in hits:
        c = hit.citation
        page = f", p. {c.page_number}" if c.page_number else ""
        evidence.append(
            EvidenceItem(
                id="",
                kind=EvidenceKind.DOCUMENT,
                title=(
                    f"{c.document_reference} v{c.version_number} - {c.document_title}"
                    f" - {c.section}{page}"
                ),
                content=hit.content[:MAX_EXCERPT_CHARS],
                source={
                    "type": "document",
                    "chunk_id": str(hit.chunk_id),
                    **c.model_dump(mode="json"),
                },
                facts={
                    "model_codes": list(model_codes.get(c.document_id, [])),
                    "doc_type": hit.doc_type.value,
                },
            )
        )
    return ToolOutput(data={"hits": len(evidence)}, evidence=evidence)


class IncidentHistoryArgs(BaseModel):
    model_code: str = Field(max_length=40)
    query: str = Field(default="", max_length=500)
    limit: int = Field(default=5, ge=1, le=10)
    exclude_reference: str | None = Field(default=None, pattern=INCIDENT_REF)


def _overlap(query: str, text: str) -> int:
    return len(set(_WORD.findall(query.lower())) & set(_WORD.findall(text.lower())))


async def search_incident_history(ctx: ToolContext, args: IncidentHistoryArgs) -> ToolOutput:
    async with ctx.session_factory() as session:
        rows = await session.execute(
            select(Incident, Equipment.tag)
            .join(Equipment, Incident.equipment_id == Equipment.id)
            .join(EquipmentModel, Equipment.model_id == EquipmentModel.id)
            .where(
                EquipmentModel.code == args.model_code,
                Incident.status.in_((IncidentStatus.RESOLVED, IncidentStatus.CLOSED)),
                Incident.root_cause.is_not(None),
            )
            .order_by(Incident.opened_at.desc())
            .limit(50)
        )
        candidates = [
            (incident, tag)
            for incident, tag in rows
            if incident.reference != args.exclude_reference
        ]
    # Rank by word overlap with the query (stable: most recent first on ties).
    ranked = sorted(
        candidates,
        key=lambda row: (
            -_overlap(args.query, f"{row[0].description} {row[0].root_cause} {row[0].resolution}")
        ),
    )[: args.limit]
    evidence = [
        EvidenceItem(
            id="",
            kind=EvidenceKind.INCIDENT,
            title=f"{incident.reference} on {tag} ({incident.type.value}, resolved)",
            content=(
                f"Description: {incident.description}\n"
                f"Confirmed root cause: {incident.root_cause}\n"
                f"Resolution: {incident.resolution or 'not recorded'}"
            )[:MAX_EXCERPT_CHARS],
            source={"type": "incident", "reference": incident.reference, "tag": tag},
            facts={
                "reference": incident.reference,
                "resolved": True,
                "model_code": args.model_code,
                "root_cause": incident.root_cause,
                "incident_type": incident.type.value,
            },
        )
        for incident, tag in ranked
    ]
    return ToolOutput(data={"hits": len(evidence)}, evidence=evidence)


# -- write tools (graph nodes only) --------------------------------------------------------
class ProposeArgs(BaseModel):
    incident_reference: str = Field(pattern=INCIDENT_REF)
    action_type: ActionType
    rationale: str = Field(min_length=10, max_length=4000)
    proposal: dict[str, Any] = Field(default_factory=dict)
    ttl_hours: int = Field(default=24, ge=1, le=168)


async def propose_intervention(ctx: ToolContext, args: ProposeArgs) -> ToolOutput:
    async with ctx.session_factory() as session:
        user = await session.get(User, ctx.user.id)
        if user is None or not user.is_active:
            raise NotFoundError("The user who started this run no longer exists or is inactive.")
        detail = await intervention_service.propose(
            session,
            InterventionCreate(
                incident_reference=args.incident_reference,
                action_type=args.action_type,
                rationale=args.rationale,
            ),
            user,
            actor_type=ActorType.AGENT,
            agent_run_id=ctx.run_id,
            proposal=args.proposal,
            ttl=timedelta(hours=args.ttl_hours),
        )
    return ToolOutput(data=detail.model_dump(mode="json"))


class InterventionArgs(BaseModel):
    reference: str = Field(pattern=INTERVENTION_REF)


async def get_intervention_status(ctx: ToolContext, args: InterventionArgs) -> ToolOutput:
    async with ctx.session_factory() as session:
        await intervention_service.get_status(session, args.reference)  # applies expiry
        detail = await intervention_service.get_detail(session, args.reference)
    return ToolOutput(data=detail.model_dump(mode="json"))


async def get_intervention(ctx: ToolContext, args: InterventionArgs) -> ToolOutput:
    """Read-only (unlike `get_intervention_status`, it never records an expiry)."""
    async with ctx.session_factory() as session:
        detail = await intervention_service.get_detail(session, args.reference)
    return ToolOutput(data=detail.model_dump(mode="json"))


class PrepareArgs(BaseModel):
    incident_reference: str = Field(pattern=INCIDENT_REF)
    action_type: ActionType
    rationale: str = Field(min_length=20, max_length=2000)


async def prepare_intervention_request(ctx: ToolContext, args: PrepareArgs) -> ToolOutput:
    """Draft for human approval: PENDING_APPROVAL, risk from policy, default expiry."""
    async with ctx.session_factory() as session:
        user = await session.get(User, ctx.user.id)
        if user is None or not user.is_active:
            raise NotFoundError("The calling user no longer exists or is inactive.")
        detail = await intervention_service.propose(
            session,
            InterventionCreate(
                incident_reference=args.incident_reference,
                action_type=args.action_type,
                rationale=args.rationale,
            ),
            user,
            actor_type=ctx.actor_type,
        )
    return ToolOutput(data=detail.model_dump(mode="json"))


async def execute_intervention(ctx: ToolContext, args: InterventionArgs) -> ToolOutput:
    async with ctx.session_factory() as session:
        detail = await intervention_service.execute_approved(
            session, args.reference, ctx.gateway, actor_user_id=ctx.user.id
        )
    return ToolOutput(data=detail.model_dump(mode="json"))


READ_TOOLS = (
    "get_equipment",
    "get_telemetry_window",
    "search_documents",
    "search_incident_history",
)


def build_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            ToolSpec(
                name="get_equipment",
                description="Equipment record: model, firmware, status, power and network "
                "upstream devices with their status.",
                input_model=EquipmentArgs,
                handler=get_equipment,
                permission=Permission.EQUIPMENT_READ,
            ),
            ToolSpec(
                name="get_telemetry_window",
                description="Per-metric telemetry summary with patterns detected by code "
                "(STOPS, RISES, DECLINES, DROPS, DRIFTS, SPIKES).",
                input_model=TelemetryArgs,
                handler=get_telemetry_window,
                permission=Permission.EQUIPMENT_READ,
            ),
            ToolSpec(
                name="search_documents",
                description="Hybrid search in manuals, troubleshooting guides, procedures "
                "and bulletins the user may read; optional equipment model filter.",
                input_model=DocumentSearchArgs,
                handler=search_documents,
                permission=Permission.DOCUMENTS_READ,
                timeout_seconds=30.0,
            ),
            ToolSpec(
                name="search_incident_history",
                description="Resolved incidents with a confirmed root cause on equipment of "
                "the given model.",
                input_model=IncidentHistoryArgs,
                handler=search_incident_history,
                permission=Permission.INCIDENTS_READ,
            ),
            ToolSpec(
                name="propose_intervention",
                description="Create an intervention awaiting human approval.",
                input_model=ProposeArgs,
                handler=propose_intervention,
                permission=Permission.INTERVENTIONS_PROPOSE,
                writes=True,
            ),
            ToolSpec(
                name="get_intervention_status",
                description="Intervention status (applies expiry).",
                input_model=InterventionArgs,
                handler=get_intervention_status,
                permission=Permission.INTERVENTIONS_READ,
                writes=True,  # may record an expiry; never offered to the model
            ),
            ToolSpec(
                name="get_intervention",
                description="Intervention details: status, risk level, rationale, approvals "
                "and execution result.",
                input_model=InterventionArgs,
                handler=get_intervention,
                permission=Permission.INTERVENTIONS_READ,
                agent_visible=False,
            ),
            ToolSpec(
                name="prepare_intervention_request",
                description="Prepare an intervention request for an open incident. It is "
                "created as PENDING_APPROVAL; a qualified person must approve it in "
                "FieldOps before anything is executed. Risk level is set by policy.",
                input_model=PrepareArgs,
                handler=prepare_intervention_request,
                permission=Permission.INTERVENTIONS_PROPOSE,
                writes=True,
                agent_visible=False,
            ),
            ToolSpec(
                name="execute_intervention",
                description="Execute an APPROVED intervention through the field gateway.",
                input_model=InterventionArgs,
                handler=execute_intervention,
                # Authorized by the APPROVED approval record, checked by the service.
                permission=None,
                writes=True,
                timeout_seconds=60.0,
            ),
        ]
    )
