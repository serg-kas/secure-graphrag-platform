"""StateGraph assembly + run_agent() entrypoint (ADR-004 §3.2)."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from orchestrator.nodes import (
    audit_node,
    generate_node,
    graph_expand_node,
    guard_in_node,
    guard_out_node,
    planner_node,
    reflect_node,
    rerank_node,
    retrieve_node,
    route_after_guard_in,
    route_after_reflect,
)
from orchestrator.state import AgentState, make_config, make_initial_state
from shared.config import Settings, get_settings


def build_graph() -> Any:
    """Compile the LangGraph state machine (without checkpointer).

    Flow (ADR-004 §3.2):
        START → guard_in → planner → retrieve → graph_expand → rerank
              → generate → reflect → (retrieve [loop] | guard_out) → END
        guard_in (blocked) → END
    """
    builder = StateGraph(AgentState)

    builder.add_node("audit", audit_node)
    builder.add_node("guard_in", guard_in_node)
    builder.add_node("planner", planner_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("graph_expand", graph_expand_node)
    builder.add_node("rerank", rerank_node)
    builder.add_node("generate", generate_node)
    builder.add_node("reflect", reflect_node)
    builder.add_node("guard_out", guard_out_node)

    builder.add_edge(START, "guard_in")
    # builder.add_conditional_edges(
    #     "guard_in",
    #     route_after_guard_in,
    #     {"blocked": END, "ok": "planner"},
    # )
    # guard_in blocked → audit → END
    builder.add_conditional_edges(
        "guard_in",
        route_after_guard_in,
        {"blocked": "audit", "ok": "planner"},
    )
    builder.add_edge("planner", "retrieve")
    builder.add_edge("retrieve", "graph_expand")
    builder.add_edge("graph_expand", "rerank")
    builder.add_edge("rerank", "generate")
    builder.add_edge("generate", "reflect")
    builder.add_conditional_edges(
        "reflect",
        route_after_reflect,
        {"retrieve": "retrieve", "end": "guard_out"},
    )
    # builder.add_edge("guard_out", END)
    builder.add_edge("guard_out", "audit")
    builder.add_edge("audit", END)

    return builder.compile()


def run_agent(
    query: str,
    roles: list[str],
    *,
    user_id: str = "anonymous",
    settings: Settings | None = None,
) -> AgentState:
    """Run the full pipeline for one query. Returns final state."""
    _ = settings or get_settings()  # ensure settings loaded
    graph = build_graph()
    state = make_initial_state(query=query, roles=roles, user_id=user_id)
    config = make_config(roles)
    return graph.invoke(state, config=config)
