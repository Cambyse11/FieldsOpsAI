"""API latency measurement (docs/evaluation.md).

Requests go through the real ASGI application (middleware, auth, CSRF, database) with an
in-process httpx client: the numbers include application and database time but no network.
Each endpoint gets warm-up requests first; percentiles are nearest-rank over the successful
samples (error responses are counted separately, never timed).
"""

import time
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any, Final

import httpx

from fieldops.core.config import Settings
from fieldops.evaluation.common import percentile
from fieldops.main import create_app

WARMUP: Final = 3


@dataclass(frozen=True, slots=True)
class Probe:
    name: str
    method: str
    path: str
    persona_email: str
    json: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ProbeResult:
    name: str
    method: str
    path: str
    samples: int
    errors: int
    error_statuses: dict[str, int]
    p50_ms: float | None
    p95_ms: float | None
    max_ms: float | None


ENGINEER: Final = "sam.rivera@fieldops.example"
TECHNICIAN: Final = "taylor.kim@fieldops.example"

PROBES: Final = (
    Probe("health_ready", "GET", "/api/v1/health/ready", TECHNICIAN),
    Probe("list_equipment", "GET", "/api/v1/equipment?limit=50", TECHNICIAN),
    Probe("list_incidents", "GET", "/api/v1/incidents?limit=50", TECHNICIAN),
    Probe("list_interventions", "GET", "/api/v1/interventions?limit=50", ENGINEER),
    Probe(
        "search_documents",
        "POST",
        "/api/v1/search",
        TECHNICIAN,
        {"query": "logger stopped sending data after firmware update", "top_k": 8},
    ),
    Probe("observability_metrics", "GET", "/api/v1/observability/metrics?days=30", ENGINEER),
)


async def _login(client: httpx.AsyncClient, email: str, password: str) -> None:
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"X-Requested-With": "fieldops-eval"},
    )
    response.raise_for_status()


async def measure(settings: Settings, password: str, samples: int = 30) -> dict[str, Any]:
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    clients: dict[str, httpx.AsyncClient] = {}
    results: list[ProbeResult] = []
    try:
        for email in {p.persona_email for p in PROBES}:
            client = httpx.AsyncClient(transport=transport, base_url="http://eval.localhost")
            await _login(client, email, password)
            clients[email] = client
        for probe in PROBES:
            client = clients[probe.persona_email]
            latencies: list[float] = []
            errors = 0
            statuses: Counter[int] = Counter()
            for i in range(WARMUP + samples):
                started = time.perf_counter()
                response = await client.request(
                    probe.method,
                    probe.path,
                    json=probe.json,
                    headers={"X-Requested-With": "fieldops-eval"},
                )
                elapsed = (time.perf_counter() - started) * 1000
                if i < WARMUP:
                    continue
                if response.status_code >= 400:
                    errors += 1  # error responses are counted, not timed
                    statuses[response.status_code] += 1
                else:
                    latencies.append(elapsed)
            results.append(
                ProbeResult(
                    name=probe.name,
                    method=probe.method,
                    path=probe.path,
                    samples=len(latencies),
                    errors=errors,
                    error_statuses={str(k): v for k, v in statuses.items()},
                    p50_ms=_round(percentile(latencies, 50)),
                    p95_ms=_round(percentile(latencies, 95)),
                    max_ms=_round(max(latencies) if latencies else None),
                )
            )
    finally:
        for client in clients.values():
            await client.aclose()
        await app.state.db.dispose()
    return {
        "samples_per_endpoint": samples,
        "warmup": WARMUP,
        "endpoints": [asdict(r) for r in results],
    }


def _round(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None
