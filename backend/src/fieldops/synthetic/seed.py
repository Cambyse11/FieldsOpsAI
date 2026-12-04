"""Load the synthetic dataset into the database.

    uv run python -m fieldops.synthetic.seed --seed 42 [--reset]

- Refuses to run when ENVIRONMENT=production.
- Demo users get the password from SEED_USER_PASSWORD (never hard-coded).
- Ground-truth failure modes are *not* written to the database (see schemas.py).
- The technical corpus is uploaded and ingested (chunked + embedded) like any upload.
- `--reset` truncates application tables first; without it, seeding a non-empty
  database is refused instead of mixing datasets, or skipped with `--skip-if-seeded`
  (used by the Docker Compose `seed` service).
"""

import argparse
import os
import sys
from datetime import UTC, datetime

from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fieldops.ai.rag.embeddings import Embedder, get_embedder
from fieldops.auth.permissions import Role
from fieldops.core.config import Environment, Settings, get_settings
from fieldops.core.db import Database
from fieldops.core.event_loop import run
from fieldops.core.security import hash_password
from fieldops.models import (
    Approval,
    Base,
    Equipment,
    EquipmentModel,
    Incident,
    Intervention,
    Site,
    TelemetryReading,
    User,
)
from fieldops.modules.audit.models import ActorType
from fieldops.modules.documents import service as document_service
from fieldops.modules.documents.enums import IngestionStatus
from fieldops.synthetic.corpus import generate_corpus
from fieldops.synthetic.generator import generate_dataset
from fieldops.synthetic.schemas import SyntheticDataset

MIN_SEED_PASSWORD_LENGTH = 12


async def _truncate_all(session: AsyncSession) -> None:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)  # names from metadata
    await session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


async def load_dataset(session: AsyncSession, data: SyntheticDataset, password: str) -> None:
    password_hash = hash_password(password)  # one hash: Argon2 is deliberately slow
    users = {u.email: u.id for u in data.users}
    session.add_all(
        User(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            clearance=u.clearance,
            password_hash=password_hash,
        )
        for u in data.users
    )
    sites = {s.code: s.id for s in data.sites}
    session.add_all(Site(id=s.id, code=s.code, name=s.name, region=s.region) for s in data.sites)
    models = {m.code: m.id for m in data.equipment_models}
    session.add_all(
        EquipmentModel(
            id=m.id, code=m.code, manufacturer=m.manufacturer, name=m.name, category=m.category
        )
        for m in data.equipment_models
    )
    await session.flush()

    equipment = {e.tag: e.id for e in data.equipment}
    session.add_all(
        Equipment(
            id=e.id,
            tag=e.tag,
            model_id=models[e.model_code],
            site_id=sites[e.site_code],
            status=e.status,
            firmware_version=e.firmware_version,
            firmware_updated_at=e.firmware_updated_at,
            installed_at=e.installed_at,
            last_seen_at=e.last_seen_at,
            powered_by_id=equipment[e.powered_by_tag] if e.powered_by_tag else None,
            connected_via_id=equipment[e.connected_via_tag] if e.connected_via_tag else None,
            attributes={},
        )
        for e in data.equipment
    )
    await session.flush()

    await session.execute(
        insert(TelemetryReading),
        [
            {
                "equipment_id": equipment[r.equipment_tag],
                "recorded_at": r.recorded_at,
                "metric": r.metric,
                "value": r.value,
            }
            for r in data.telemetry
        ],
    )

    incidents = {i.reference: i for i in data.incidents}
    session.add_all(
        Incident(
            id=i.id,
            reference=i.reference,
            equipment_id=equipment[i.equipment_tag],
            type=i.type,
            severity=i.severity,
            status=i.status,
            description=i.description,
            root_cause=i.root_cause,
            resolution=i.resolution,
            reported_by_id=users[i.reported_by_email],
            opened_at=i.opened_at,
            resolved_at=i.resolved_at,
        )
        for i in data.incidents
    )
    await session.flush()

    interventions = {i.reference: i.id for i in data.interventions}
    session.add_all(
        Intervention(
            id=i.id,
            reference=i.reference,
            incident_id=incidents[i.incident_reference].id,
            equipment_id=equipment[i.equipment_tag],
            action_type=i.action_type,
            risk_level=i.risk_level,
            status=i.status,
            rationale=i.rationale,
            proposal={"source": "synthetic-seed"},
            idempotency_key=i.idempotency_key,
            requested_by_id=users[i.requested_by_email],
            requested_at=i.requested_at,
            executed_at=i.executed_at,
            execution_result={"simulated": True} if i.executed_at else None,
        )
        for i in data.interventions
    )
    await session.flush()
    session.add_all(
        Approval(
            id=a.id,
            intervention_id=interventions[a.intervention_reference],
            decided_by_id=users[a.decided_by_email],
            decision=a.decision,
            comment=a.comment,
            decided_at=a.decided_at,
        )
        for a in data.approvals
    )


async def load_corpus(
    session_factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    uploader_email: str,
    max_bytes: int,
) -> int:
    """Upload every corpus document as the given user, then ingest them (chunk + embed)."""
    async with session_factory() as session:
        uploader = await session.scalar(select(User).where(User.email == uploader_email))
        if uploader is None:
            raise SystemExit(f"Corpus uploader {uploader_email} does not exist.")
        version_ids = []
        for document in generate_corpus():
            _, version = await document_service.create_document(
                session,
                uploader,
                title=document.title,
                doc_type=document.doc_type,
                classification=document.classification,
                upload=document_service.UploadedFile(
                    document.filename, document.body.encode("utf-8")
                ),
                max_bytes=max_bytes,
                reference=document.key,
                actor_type=ActorType.SYSTEM,
            )
            version_ids.append(version.id)
        await session.commit()
    statuses = [
        await document_service.ingest_version(session_factory, embedder, version_id)
        for version_id in version_ids
    ]
    if any(status is not IngestionStatus.READY for status in statuses):
        raise SystemExit("Corpus ingestion failed; see logs.")
    return len(version_ids)


async def seed(
    settings: Settings,
    *,
    seed_value: int,
    reset: bool,
    password: str,
    skip_if_seeded: bool = False,
) -> None:
    if settings.environment is Environment.PRODUCTION:
        raise SystemExit("Refusing to load synthetic data with ENVIRONMENT=production.")
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            if reset:
                await _truncate_all(session)
            elif await session.scalar(select(func.count()).select_from(User)):
                if skip_if_seeded:
                    print("Database already holds data; nothing seeded.")
                    return
                raise SystemExit("Database is not empty. Re-run with --reset to replace its data.")
            data = generate_dataset(seed_value, reference_time=datetime.now(UTC))
            await load_dataset(session, data, password)
            await session.commit()
        admin = next(u.email for u in data.users if u.role is Role.ADMIN)
        documents = await load_corpus(
            db.session_factory, get_embedder(settings), admin, settings.max_upload_bytes
        )
        print(
            f"Seeded {len(data.equipment)} equipment, {len(data.incidents)} incidents, "
            f"{len(data.interventions)} interventions, {len(data.telemetry)} telemetry readings, "
            f"{documents} documents "
            f"(seed={seed_value}, reference_time={data.reference_time.isoformat()})."
        )
    finally:
        await db.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the FieldOps AI synthetic dataset.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reset", action="store_true", help="truncate application tables first")
    parser.add_argument(
        "--skip-if-seeded",
        action="store_true",
        help="exit successfully when the database already holds data (container start-up)",
    )
    args = parser.parse_args()

    password = os.environ.get("SEED_USER_PASSWORD") or _password_from_dotenv()
    if not password or len(password) < MIN_SEED_PASSWORD_LENGTH:
        sys.exit(f"Set SEED_USER_PASSWORD (at least {MIN_SEED_PASSWORD_LENGTH} characters).")
    run(
        seed(
            get_settings(),
            seed_value=args.seed,
            reset=args.reset,
            password=password,
            skip_if_seeded=args.skip_if_seeded,
        )
    )


def _password_from_dotenv() -> str | None:
    """SEED_USER_PASSWORD is not an application setting, so read it from .env directly."""
    for candidate in ("../.env", ".env"):
        try:
            with open(candidate, encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("SEED_USER_PASSWORD="):
                        return line.split("=", 1)[1].strip()
        except FileNotFoundError:
            continue
    return None


if __name__ == "__main__":
    main()
