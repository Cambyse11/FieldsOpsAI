"""MCP server through real MCP client sessions.

In-process sessions exercise the stdio identity mode (token fixed at startup); Streamable
HTTP sessions go through the ASGI app with `Authorization: Bearer` headers, as a remote
client would. Retrieval uses the deterministic hash embedder, like the other tests.
"""

import contextlib
import json
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from sqlalchemy import select

from fieldops.ai.rag.embeddings import HashEmbedder
from fieldops.auth import api_tokens
from fieldops.core.config import Settings
from fieldops.core.db import Database
from fieldops.core.event_loop import run
from fieldops.mcp_server.server import MCP_TOOLS, McpDependencies, build_server, http_app
from fieldops.modules.audit.models import ActorType, AuditLog
from fieldops.modules.users.models import ApiToken, User
from tests.integration.conftest import ENGINEER, TECHNICIAN, login
from tests.integration.test_agent_graph import SCENARIO, _close_incident

pytestmark = pytest.mark.usefixtures("seeded_database")

BASE = "http://127.0.0.1:8001"
RESTRICTED_REF = "SA-2026-002"
RESTRICTED_QUERY = "maintenance interface exposed on the cellular network APN"


async def _issue(settings: Settings, email: str) -> tuple[str, str]:
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            user = await session.scalar(select(User).where(User.email == email))
            assert user is not None
            issued = await api_tokens.issue(session, user, "mcp-tests", timedelta(days=1))
            return issued.secret, str(issued.token.id)
    finally:
        await db.dispose()


async def _revoke(settings: Settings, email: str, token_id: str) -> None:
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            user = await session.scalar(select(User).where(User.email == email))
            assert user is not None
            token = await session.get(ApiToken, token_id)
            assert token is not None
            await api_tokens.revoke(session, user, token.id)
    finally:
        await db.dispose()


async def _audit(settings: Settings, action: str, token_id: str) -> list[AuditLog]:
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            rows = await session.scalars(
                select(AuditLog).where(AuditLog.action == action, AuditLog.resource_id == token_id)
            )
            return list(rows)
    finally:
        await db.dispose()


@contextlib.asynccontextmanager
async def _deps(
    settings: Settings, token: str | None = None, calls_per_minute: int = 60
) -> AsyncIterator[McpDependencies]:
    db = Database(settings)
    embedder = HashEmbedder()
    try:
        yield McpDependencies(
            session_factory=db.session_factory,
            embedder=lambda: embedder,
            reranker=lambda: None,
            calls_per_minute=calls_per_minute,
            static_token=token,
        )
    finally:
        await db.dispose()


@contextlib.asynccontextmanager
async def stdio_like(settings: Settings, token: str, **kwargs: Any) -> AsyncIterator[Client]:
    async with _deps(settings, token, **kwargs) as deps, Client(build_server(deps)) as client:
        yield client


@contextlib.asynccontextmanager
async def http(settings: Settings, token: str | None) -> AsyncIterator[httpx2.AsyncClient]:
    async with _deps(settings) as deps:
        app = http_app(deps)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with (
            app.router.lifespan_context(app),
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url=BASE, headers=headers
            ) as raw,
        ):
            yield raw


def _structured(result: Any) -> dict[str, Any]:
    assert not result.is_error, result.content
    data: dict[str, Any] = result.structured_content
    assert json.loads(result.content[0].text) == data  # text and structured views agree
    return data


def _text(result: Any) -> str:
    assert result.is_error
    return str(result.content[0].text)


@pytest.fixture
def technician_token(settings: Settings) -> Iterator[tuple[str, str]]:
    secret, token_id = run(_issue(settings, TECHNICIAN))
    yield secret, token_id
    run(_revoke(settings, TECHNICIAN, token_id))  # stay under the per-user token limit


@pytest.fixture
def incident(client: TestClient, settings: Settings) -> Iterator[str]:
    login(client, TECHNICIAN)
    response = client.post(
        "/api/v1/incidents",
        json={
            "equipment_tag": SCENARIO,
            "type": "DATA_ACQUISITION_FAILURE",
            "severity": "HIGH",
            "description": "Logger stopped sending data after the firmware update.",
        },
    )
    assert response.status_code == 201, response.text
    reference: str = response.json()["reference"]
    yield reference
    run(_close_incident(settings, reference))


def test_only_the_curated_tools_are_listed(
    settings: Settings, technician_token: tuple[str, str]
) -> None:
    async def scenario() -> None:
        async with stdio_like(settings, technician_token[0]) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == set(MCP_TOOLS)
            assert not any("approv" in name or "execut" in name for name in tools)
            assert all(t.annotations is not None for t in tools.values())
            writes = {
                n for n, t in tools.items() if t.annotations and not t.annotations.read_only_hint
            }
            assert writes == {"prepare_intervention_request"}
            schema = tools["get_equipment"].input_schema
            assert schema["properties"]["tag"]["pattern"] == r"^EQ-\d{3,6}$"

    run(scenario())


def test_read_tools_return_data_and_audit_as_mcp(
    settings: Settings, technician_token: tuple[str, str]
) -> None:
    secret, token_id = technician_token

    async def scenario() -> None:
        async with stdio_like(settings, secret) as client:
            equipment = _structured(await client.call_tool("get_equipment", {"tag": SCENARIO}))
            assert equipment["tag"] == SCENARIO
            assert equipment["results"][0]["kind"] == "EQ"
            docs = _structured(
                await client.call_tool(
                    "search_documentation", {"query": "logger stopped after firmware update"}
                )
            )
            assert docs["hits"] == len(docs["results"]) > 0
            assert all(r["source"]["document_reference"] for r in docs["results"])
            history = _structured(
                await client.call_tool(
                    "search_incident_history",
                    {"model_code": equipment["model_code"], "query": "firmware"},
                )
            )
            assert all(r["kind"] == "INC" for r in history["results"])
        audits = await _audit(settings, "mcp.tool.get_equipment", token_id)
        assert len(audits) == 1
        assert audits[0].actor_type is ActorType.MCP
        assert audits[0].resource_type == "api_token"
        assert audits[0].details["ok"] is True

    run(scenario())


def test_document_search_respects_the_token_owners_clearance(settings: Settings) -> None:
    def refs(result: Any) -> set[str]:
        return {r["source"]["document_reference"] for r in _structured(result)["results"]}

    async def search(email: str) -> set[str]:
        secret, token_id = await _issue(settings, email)
        try:
            async with stdio_like(settings, secret) as client:
                return refs(
                    await client.call_tool(
                        "search_documentation", {"query": RESTRICTED_QUERY, "top_k": 8}
                    )
                )
        finally:
            await _revoke(settings, email, token_id)

    assert RESTRICTED_REF in run(search(ENGINEER))
    assert RESTRICTED_REF not in run(search(TECHNICIAN))


def test_prepare_creates_a_draft_that_still_needs_human_approval(
    client: TestClient, settings: Settings, incident: str, technician_token: tuple[str, str]
) -> None:
    secret, token_id = technician_token

    async def scenario() -> dict[str, Any]:
        async with stdio_like(settings, secret) as mcp_client:
            draft = _structured(
                await mcp_client.call_tool(
                    "prepare_intervention_request",
                    {
                        "incident_reference": incident,
                        "action_type": "FIRMWARE_ROLLBACK",
                        "rationale": "Data stopped right after the firmware update (SB-2026-014).",
                    },
                )
            )
            fetched = _structured(
                await mcp_client.call_tool("get_intervention", {"reference": draft["reference"]})
            )
            assert fetched["status"] == "PENDING_APPROVAL"
            return draft

    draft = run(scenario())
    assert draft["status"] == "PENDING_APPROVAL"
    assert draft["risk_level"] == "HIGH"  # from the action policy, not from the caller
    assert draft["requested_by"] == "Taylor Kim"  # the token owner (TECHNICIAN)
    assert draft["agent_run_id"] is None
    assert len(run(_audit(settings, "mcp.tool.prepare_intervention_request", token_id))) == 1

    # Approval only exists in the REST API, under the usual rules.
    login(client, TECHNICIAN)
    denied = client.post(
        f"/api/v1/interventions/{draft['reference']}/approve",
        json={"comment": "self approval"},
        headers={"Idempotency-Key": f"mcp-{draft['reference']}"},
    )
    assert denied.status_code == 403


@pytest.mark.parametrize(
    "name",
    [
        "execute_intervention",
        "approve_intervention",
        "get_telemetry_window",
        "propose_intervention",
    ],
)
def test_unexposed_tools_do_not_exist(
    settings: Settings, technician_token: tuple[str, str], name: str
) -> None:
    secret, token_id = technician_token

    async def scenario() -> None:
        async with stdio_like(settings, secret) as client:
            result = await client.call_tool(name, {"reference": "INT-2026-0001", "tag": SCENARIO})
            assert "Unknown tool" in _text(result)
        audits = await _audit(settings, f"mcp.tool.{name}", token_id)
        assert [a.details["ok"] for a in audits] == [False]

    run(scenario())


def test_invalid_arguments_are_rejected_by_the_registry(
    settings: Settings, technician_token: tuple[str, str]
) -> None:
    async def scenario() -> None:
        async with stdio_like(settings, technician_token[0]) as client:
            bad = await client.call_tool("get_equipment", {"tag": "EQ-1; DROP TABLE equipment"})
            assert "Invalid arguments" in _text(bad)
            missing = await client.call_tool("get_equipment", {"tag": "EQ-99999"})
            assert missing.is_error

    run(scenario())


def test_rate_limit_per_user(settings: Settings, technician_token: tuple[str, str]) -> None:
    async def scenario() -> None:
        async with stdio_like(settings, technician_token[0], calls_per_minute=2) as client:
            for _ in range(2):
                _structured(await client.call_tool("get_equipment", {"tag": SCENARIO}))
            limited = await client.call_tool("get_equipment", {"tag": SCENARIO})
            assert "Rate limit" in _text(limited)

    run(scenario())


def test_revocation_applies_to_a_running_stdio_session(
    settings: Settings, technician_token: tuple[str, str]
) -> None:
    secret, token_id = technician_token

    async def scenario() -> None:
        async with stdio_like(settings, secret) as client:
            _structured(await client.call_tool("get_equipment", {"tag": SCENARIO}))
            await _revoke(settings, TECHNICIAN, token_id)
            with pytest.raises(MCPError, match="Invalid, expired or revoked"):
                await client.call_tool("get_equipment", {"tag": SCENARIO})

    run(scenario())


def test_http_requires_a_valid_bearer_token(
    settings: Settings, technician_token: tuple[str, str]
) -> None:
    secret, token_id = technician_token
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    headers = {"Accept": "application/json, text/event-stream"}

    async def scenario() -> None:
        async with http(settings, None) as anonymous:
            response = await anonymous.post("/mcp", json=body, headers=headers)
            assert response.status_code == 401
            assert response.headers["www-authenticate"].startswith("Bearer")
        async with http(settings, "fo_pat_not-a-real-token") as forged:
            assert (await forged.post("/mcp", json=body, headers=headers)).status_code == 401

        async with http(settings, secret) as raw:
            transport = streamable_http_client(f"{BASE}/mcp", http_client=raw)
            async with Client(transport) as client:
                result = await client.call_tool("get_equipment", {"tag": SCENARIO})
                assert _structured(result)["tag"] == SCENARIO
            await _revoke(settings, TECHNICIAN, token_id)
            assert (await raw.post("/mcp", json=body, headers=headers)).status_code == 401

    run(scenario())
