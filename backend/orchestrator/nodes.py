"""LangGraph nodes (ADR-004 §3.3). Each node is a pure function (state, config) → partial state."""

from __future__ import annotations

import time
from typing import Any

from langchain_core.runnables import RunnableConfig

from guardrails import (
    detect_injection,
    mask_pii,
    validate_citations,
)
from orchestrator.audit import write_audit
from orchestrator.llm import make_llm
from orchestrator.reranker import SimpleReranker
from orchestrator.retriever import graph_expand, vector_search
from orchestrator.state import AgentState, get_roles_from_config
from shared.config import get_settings
from shared.logging import get_logger

_log = get_logger(__name__)


# ---------------------------------------------------------------------------
# guard_in: PII + prompt injection
# ---------------------------------------------------------------------------

def guard_in_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    query = state.get("query", "")
    inj = detect_injection(query)
    if inj:
        reasons = ", ".join(h.rule for h in inj)
        _log.warning("Blocked input: prompt injection (%s)", reasons)
        return {
            "blocked": True,
            "blocked_reason": f"prompt_injection: {reasons}",
            "answer": "Запрос заблокирован: обнаружены признаки prompt injection.",
        }

    masked_query, pii_hits = mask_pii(query)
    if pii_hits:
        _log.info("PII masked in query: %s", [h.kind for h in pii_hits])
    return {
        "blocked": False,
        "blocked_reason": "",
        "query": masked_query,
    }


def route_after_guard_in(state: AgentState) -> str:
    return "blocked" if state.get("blocked") else "ok"


# ---------------------------------------------------------------------------
# planner: Plan-and-Solve (MVP: simple plan)
# ---------------------------------------------------------------------------

def planner_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    query = state.get("query", "")
    return {
        "plan": [f"retrieve context for: {query[:120]}"],
        "next_action": "retrieve",
        "iteration": state.get("iteration", 0) + 1,
    }


# ---------------------------------------------------------------------------
# retrieve: Qdrant vector search with RBAC (roles from config, NOT state)
# ---------------------------------------------------------------------------

def retrieve_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    settings = get_settings()
    roles = get_roles_from_config(config)  # SECURITY: trusted source, not state
    hits = vector_search(settings, state.get("query", ""), roles)
    _log.info("Retrieved %d vector hits for roles=%s", len(hits), roles)
    return {"vector_hits": hits}


# ---------------------------------------------------------------------------
# graph_expand: Neo4j expand with RBAC on every node of path
# ---------------------------------------------------------------------------

def graph_expand_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    settings = get_settings()
    roles = get_roles_from_config(config)
    chunk_ids = [h["id"] for h in state.get("vector_hits", []) if h.get("type") == "chunk"]
    nodes, edges = graph_expand(settings, chunk_ids, roles)
    _log.info("Graph expand: %d nodes, %d edges (roles=%s)", len(nodes), len(edges), roles)
    return {"graph_nodes": nodes, "graph_edges": edges}


# ---------------------------------------------------------------------------
# rerank: merge vector_hits + graph_nodes → rerank → reranked_context
# ---------------------------------------------------------------------------

def rerank_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    settings = get_settings()
    merged: list[dict[str, Any]] = []
    merged.extend(state.get("vector_hits", []))
    merged.extend(state.get("graph_nodes", []))

    reranker = SimpleReranker()
    top = reranker.rerank(state.get("query", ""), merged, settings.agent_rerank_top_n)
    return {"reranked_context": top}


# ---------------------------------------------------------------------------
# generate: LLM (vLLM or Echo fallback)
# ---------------------------------------------------------------------------

def generate_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    settings = get_settings()
    roles = get_roles_from_config(config)
    llm = make_llm(settings)
    result = llm.generate(
        query=state.get("query", ""),
        context=state.get("reranked_context", []),
        roles=roles,
    )
    return {
        "answer": result.answer,
        "used_chunk_ids": result.used_chunk_ids,
        "used_node_ids": result.used_node_ids,
    }


# ---------------------------------------------------------------------------
# reflect: decide whether to retry retrieval or finish
# ---------------------------------------------------------------------------

def reflect_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """MVP: finish after first generation.

    Future: LLM-based sufficiency check → retry with refined query.
    """
    return {"next_action": "end"}


def route_after_reflect(state: AgentState) -> str:
    return "retrieve" if state.get("next_action") == "retrieve" else "end"


# ---------------------------------------------------------------------------
# guard_out: citation check + output PII
# ---------------------------------------------------------------------------

def guard_out_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    used = state.get("used_chunk_ids", []) + state.get("used_node_ids", [])
    allowed = [c["id"] for c in state.get("reranked_context", []) if c.get("id")]

    ok, offending = validate_citations(used, allowed)
    if not ok:
        _log.warning("Output blocked: citation check failed, offending=%s", offending[:5])
        return {
            "output_blocked": True,
            "output_blocked_reason": f"citation_check_failed: {offending[:3]}",
            "answer": "Ответ заблокирован: обнаружены ссылки на неразрешённые источники.",
        }

    answer = state.get("answer", "")
    masked, pii_hits = mask_pii(answer)
    if pii_hits:
        _log.info("PII masked in output: %s", [h.kind for h in pii_hits])

    return {
        "output_blocked": False,
        "output_blocked_reason": "",
        "answer": masked,
    }


# ---------------------------------------------------------------------------
# audit: write audit_logs + audit_events (ADR-003 §6, ADD §9)
# ---------------------------------------------------------------------------

def audit_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    settings = get_settings()
    roles = get_roles_from_config(config)

    blocked = bool(state.get("blocked", False))
    output_blocked = bool(state.get("output_blocked", False))
    decision = "blocked" if (blocked or output_blocked) else "allowed"
    reason = state.get("blocked_reason", "") or state.get("output_blocked_reason", "")

    started = state.get("started_at", 0.0)
    latency_ms = int((time.monotonic() - started) * 1000) if started else 0

    allowed_items = [
        {
            "id": c.get("id", ""),
            "source": c.get("source", "qdrant"),
            "type": c.get("type", "chunk"),
        }
        for c in state.get("reranked_context", [])
        if c.get("id")
    ]

    log_id = write_audit(
        settings,
        user_id=state.get("user_id"),
        thread_id=config.get("configurable", {}).get("thread_id"),
        query=state.get("query", ""),
        roles=roles,
        decision=decision,
        blocked_reason=reason,
        iteration_count=state.get("iteration", 0),
        latency_ms=latency_ms,
        allowed_items=allowed_items,
    )
    return {"audit_log_id": log_id}
