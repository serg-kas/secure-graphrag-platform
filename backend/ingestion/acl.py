"""ACL propagation for ingestion (ADR-003 §5).

Source of truth: Document.acl_tags.
Copied to every Chunk (and later to every Entity) during ingestion.

Fail-closed: empty acl_tags → only admin will have access (ADR-003 §4.2).
"""

from __future__ import annotations

from typing import Protocol


class HasAclTags(Protocol):
    """Anything with an `acl_tags` list attribute (Chunk, Entity, ...)."""

    acl_tags: list[str]


def normalize_acl(tags: list[str] | None) -> list[str]:
    """Strip whitespace, drop empties, dedup preserving order."""
    if not tags:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for t in tags:
        if not isinstance(t, str):
            continue
        t = t.strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def propagate_acl(doc_acl: list[str], items: list[HasAclTags]) -> None:
    """Copy normalized document ACL onto every item (in-place)."""
    normalized = normalize_acl(doc_acl)
    for item in items:
        item.acl_tags = list(normalized)


def validate_acl(tags: list[str]) -> tuple[bool, str]:
    """Check ACL is non-empty. Empty → fail-closed warning.

    Returns:
        (ok, message). If ok is False, ingestion should still proceed
        (document becomes admin-only), but must log the warning.
    """
    if not normalize_acl(tags):
        return False, "acl_tags is empty (fail-closed: only admin will have access)"
    return True, ""
