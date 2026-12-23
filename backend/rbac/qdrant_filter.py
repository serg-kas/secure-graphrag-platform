"""Qdrant payload filter for RBAC (ADR-003 §6).

Semantics:
    acl_tags ∩ user_roles ≠ ∅   (MatchAny)

Fail-closed:
    empty roles → match nothing (use MatchValue with impossible tag `__none__`)

See also: ADR-003 §4.2 (fail-closed), §6 (pre-filter).
"""

from __future__ import annotations

from qdrant_client.models import (
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
)

# Sentinel that can never appear as a real role. Used to force "no match"
# when the user has no roles — fail-closed instead of returning everything.
_NO_ROLE_SENTINEL = "__sgrag_no_role__"


def build_qdrant_filter(roles: list[str] | None) -> Filter:
    """Build Qdrant filter for `chunks` collection.

    Args:
        roles: user roles from verified JWT. Empty/None → fail-closed filter.

    Returns:
        Filter:
            must=[ FieldCondition(key="acl_tags", match=MatchAny(any=roles)) ]

    Semantics:
        A chunk matches if at least one of its acl_tags is in user's roles.
        This is the "intersection ≠ ∅" rule (ADR-003 §6).
    """
    # Strip whitespace and drop empties; dedup preserving order.
    cleaned: list[str] = []
    seen: set[str] = set()
    for r in roles or []:
        if not isinstance(r, str):
            continue
        r = r.strip()
        if r and r not in seen:
            seen.add(r)
            cleaned.append(r)

    if not cleaned:
        # Fail-closed: match a tag that never exists → zero results.
        return Filter(
            must=[
                FieldCondition(
                    key="acl_tags",
                    match=MatchValue(value=_NO_ROLE_SENTINEL),
                )
            ]
        )

    return Filter(
        must=[
            FieldCondition(
                key="acl_tags",
                match=MatchAny(any=cleaned),
            )
        ]
    )
