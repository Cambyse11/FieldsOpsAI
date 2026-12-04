"""The diagnostic agent graph (docs/architecture.md section 6, ADR-0003).

    classify ─┬─ OUT_OF_SCOPE ─────────────────────────────────────────────┐
              ├─ TECHNICAL_QUESTION ─ answer_retrieval ─ answer ───────────┤
              └─ DIAGNOSE ─ identify_entity (may interrupt: clarification) │
                    ├─ not identified ─────────────────────────────────────┤
                    └─ equipment_data ┐                                    │
                       document_retrieval ├─ analyze ⇄ run_tools (bounded) │
                       incident_history ┘      │                           │
                                         validate_evidence                 │
                                    ├─ LOW / INSUFFICIENT ─────────────────┤
                                    └─ plan_actions                        │
                                         ├─ nothing submitted ─────────────┤
                                         └─ human_approval (interrupt)     │
                                              ├─ rejected / expired ───────┤
                                              └─ execute_action ───────────┴─ final_report

State is checkpointed after every node, so a run survives restarts and resumes exactly
where it paused (clarification or approval).
"""

import inspect
from enum import Enum
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel

from fieldops.ai.agent import nodes, state
from fieldops.ai.agent.nodes import AgentContext
from fieldops.ai.agent.state import AgentState
from fieldops.ai.providers import base as provider_base
from fieldops.modules.incidents import enums as incident_enums
from fieldops.modules.interventions import enums as intervention_enums
from fieldops.observability.tracing import traced_node

RETRIEVAL_NODES = ("equipment_data", "document_retrieval", "incident_history")


def checkpoint_types() -> list[tuple[str, str]]:
    """Every class the state may contain: the only types checkpoints may deserialize."""
    allowed: list[tuple[str, str]] = []
    for module in (state, provider_base, incident_enums, intervention_enums):
        for name, obj in vars(module).items():
            if (
                inspect.isclass(obj)
                and obj.__module__ == module.__name__
                and issubclass(obj, BaseModel | Enum)
            ):
                allowed.append((module.__name__, name))
    return sorted(allowed)


def checkpoint_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=checkpoint_types())


type AgentGraph = CompiledStateGraph[AgentState, AgentContext, Any, Any]


def build_graph(checkpointer: BaseCheckpointSaver[Any] | None) -> AgentGraph:
    graph = StateGraph(AgentState, context_schema=AgentContext)
    for name in (
        "classify",
        "identify_entity",
        *RETRIEVAL_NODES,
        "analyze",
        "run_tools",
        "validate_evidence",
        "plan_actions",
        "human_approval",
        "execute_action",
        "answer_retrieval",
        "answer",
        "final_report",
    ):
        graph.add_node(name, traced_node(name, getattr(nodes, name)))

    graph.add_edge(START, "classify")
    graph.add_conditional_edges(
        "classify",
        nodes.route_after_classify,
        ["final_report", "answer_retrieval", "identify_entity"],
    )
    graph.add_edge("answer_retrieval", "answer")
    graph.add_edge("answer", "final_report")
    graph.add_conditional_edges(
        "identify_entity", nodes.route_after_identification, [*RETRIEVAL_NODES, "final_report"]
    )
    graph.add_edge(list(RETRIEVAL_NODES), "analyze")  # join: waits for all three
    graph.add_conditional_edges(
        "analyze", nodes.route_after_analysis, ["run_tools", "validate_evidence"]
    )
    graph.add_edge("run_tools", "analyze")
    graph.add_conditional_edges(
        "validate_evidence", nodes.route_after_validation, ["plan_actions", "final_report"]
    )
    graph.add_conditional_edges(
        "plan_actions", nodes.route_after_planning, ["human_approval", "final_report"]
    )
    graph.add_conditional_edges(
        "human_approval", nodes.route_after_approval, ["execute_action", "final_report"]
    )
    graph.add_edge("execute_action", "final_report")
    graph.add_edge("final_report", END)
    return graph.compile(checkpointer=checkpointer)
