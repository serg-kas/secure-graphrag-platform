"""AgentState + config helpers (ADR-004 §3.1)."""

from __future__ import annotations

import time
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig


class AgentState(TypedDict, total=False):
    """State passed between LangGraph nodes.

    SECURITY NOTE (ADR-004 §6):
        `roles` in state is for traceability/logging only. Actual RBAC
        filtering reads roles from `config["configurable"]["roles"]`,
        which the API layer populates from the verified JWT.
        State can be tampered via checkpoints; config cannot.
    """

    # --- Input ---
    query: str
    user_id: str
    roles: list[str]              # traceability only

    # --- Guardrails (input) ---
    blocked: bool
    blocked_reason: str

    # --- Planning ---
    plan: list[str]
    iteration: int
    max_iterations: int
    next_action: str              # "retrieve" | "end"

    # --- Retrieval ---
    vector_hits: list[dict[str, Any]]
    graph_nodes: list[dict[str, Any]]
    graph_edges: list[dict[str, Any]]
    reranked_context: list[dict[str, Any]]

    # --- Generation ---
    answer: str
    used_chunk_ids: list[str]
    used_node_ids: list[str]

    # --- Output guardrail ---
    output_blocked: bool
    output_blocked_reason: str

    # --- Audit ---
    started_at: float
    audit_log_id: int | None


def get_roles_from_config(config: RunnableConfig) -> list[str]:
    """Read roles from trusted config (JWT-verified at API layer)."""
    return list(config.get("configurable", {}).get("roles", []))


def make_initial_state(
    query: str,
    roles: list[str],
    *,
    user_id: str = "anonymous",
    max_iterations: int = 5,
) -> AgentState:
    """Build initial state for graph.invoke()."""
    return AgentState(
        query=query,
        user_id=user_id,
        roles=list(roles),
        blocked=False,
        blocked_reason="",
        plan=[],
        iteration=0,
        max_iterations=max_iterations,
        next_action="",
        vector_hits=[],
        graph_nodes=[],
        graph_edges=[],
        reranked_context=[],
        answer="",
        used_chunk_ids=[],
        used_node_ids=[],
        output_blocked=False,
        output_blocked_reason="",
        started_at=time.monotonic(),
        audit_log_id=None,
    )


def make_config(roles: list[str], thread_id: str | None = None) -> RunnableConfig:
    """Build config with trusted roles (+ optional thread_id for checkpointer)."""
    configurable: dict[str, Any] = {"roles": list(roles)}
    if thread_id:
        configurable["thread_id"] = thread_id
    return {"configurable": configurable}
