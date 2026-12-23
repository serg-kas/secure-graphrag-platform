"""Citation check: every cited id must be in the allowed set (ADR-003 §6)."""

from __future__ import annotations


def validate_citations(
    used_ids: list[str] | set[str],
    allowed_ids: list[str] | set[str],
) -> tuple[bool, list[str]]:
    """Check that all used ids are in allowed_ids.

    Args:
        used_ids: chunk_id / node_id cited by LLM in the answer.
        allowed_ids: ids that passed RBAC filter.

    Returns:
        (ok, offending_ids). ok=False if any used id is not allowed.
    """
    used = set(used_ids or [])
    allowed = set(allowed_ids or [])
    offending = sorted(used - allowed)
    return (len(offending) == 0, offending)
