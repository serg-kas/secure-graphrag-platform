"""Unit tests for RBAC filters (ADR-003 §6, §7)."""

from __future__ import annotations

from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue

from rbac import (
    GRAPH_PATH_FILTER_TEMPLATE,
    build_graph_params,
    build_qdrant_filter,
    build_seed_entities_match,
)
from rbac.models import UserRoles

# ---------------------------------------------------------------------------
# Qdrant filter
# ---------------------------------------------------------------------------

class TestQdrantFilter:
    def _extract_condition(self, f: Filter) -> FieldCondition:
        assert f.must is not None, "filter must have `must` conditions"
        assert len(f.must) == 1, f"expected exactly one must-condition, got {len(f.must)}"
        cond = f.must[0]
        assert isinstance(cond, FieldCondition), f"expected FieldCondition, got {type(cond)}"
        return cond

    def test_single_role(self) -> None:
        f = build_qdrant_filter(["finance"])
        cond = self._extract_condition(f)
        assert cond.key == "acl_tags"
        assert isinstance(cond.match, MatchAny)
        assert cond.match.any == ["finance"]

    def test_multiple_roles(self) -> None:
        f = build_qdrant_filter(["finance", "hr"])
        cond = self._extract_condition(f)
        assert isinstance(cond.match, MatchAny)
        assert set(cond.match.any) == {"finance", "hr"}

    def test_empty_roles_fail_closed(self) -> None:
        """Empty roles must match nothing (not everything)."""
        f = build_qdrant_filter([])
        cond = self._extract_condition(f)
        assert cond.key == "acl_tags"
        assert isinstance(cond.match, MatchValue), (
            "empty roles should use MatchValue sentinel (fail-closed), not MatchAny"
        )
        # sentinel must not be a real role name
        assert cond.match.value != "finance"
        assert cond.match.value != "admin"

    def test_none_roles_fail_closed(self) -> None:
        f = build_qdrant_filter(None)
        cond = self._extract_condition(f)
        assert isinstance(cond.match, MatchValue)

    def test_whitespace_roles_ignored(self) -> None:
        f = build_qdrant_filter(["  ", "finance", "", "  hr  "])
        cond = self._extract_condition(f)
        assert isinstance(cond.match, MatchAny)
        # cleaned: ["finance", "hr"]
        assert set(cond.match.any) == {"finance", "hr"}

    def test_all_whitespace_fail_closed(self) -> None:
        f = build_qdrant_filter(["   ", ""])
        cond = self._extract_condition(f)
        assert isinstance(cond.match, MatchValue)


# ---------------------------------------------------------------------------
# Neo4j / Cypher
# ---------------------------------------------------------------------------

class TestCypherParams:
    def test_roles_passed_through(self) -> None:
        params = build_graph_params(["finance", "hr"])
        assert params == {"user_roles": ["finance", "hr"]}

    def test_empty_roles_is_empty_list(self) -> None:
        """Empty roles → empty list (Cypher `any(r IN [] ...)` is false → fail-closed)."""
        params = build_graph_params([])
        assert params == {"user_roles": []}

    def test_none_roles_is_empty_list(self) -> None:
        params = build_graph_params(None)
        assert params == {"user_roles": []}

    def test_whitespace_cleaned(self) -> None:
        params = build_graph_params(["  ", "finance", ""])
        assert params == {"user_roles": ["finance"]}


class TestCypherFragments:
    def test_path_filter_checks_every_node(self) -> None:
        """Filter must be `all(x IN nodes(path) ...)`, not just seed."""
        assert "all(x IN nodes(path)" in GRAPH_PATH_FILTER_TEMPLATE
        assert "x.acl_tags" in GRAPH_PATH_FILTER_TEMPLATE
        assert "$user_roles" in GRAPH_PATH_FILTER_TEMPLATE

    def test_seed_match_filters_seed_entity(self) -> None:
        frag = build_seed_entities_match(["finance"])
        assert "e.acl_tags" in frag
        assert "$user_roles" in frag
        assert frag.strip().startswith("AND")

    def test_seed_match_works_with_empty_roles(self) -> None:
        """Fragment itself is role-agnostic; emptiness is in params."""
        frag = build_seed_entities_match([])
        assert "$user_roles" in frag


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class TestUserRoles:
    def test_dedup_preserves_order(self) -> None:
        ur = UserRoles(user_id="u1", roles=["finance", "hr", "finance", "admin", "hr"])
        assert ur.roles == ["finance", "hr", "admin"]

    def test_strips_whitespace(self) -> None:
        ur = UserRoles(user_id="u1", roles=["  finance  ", " hr"])
        assert ur.roles == ["finance", "hr"]

    def test_empty_roles(self) -> None:
        ur = UserRoles(user_id="u1", roles=[])
        assert ur.is_empty
        assert ur.as_filter_list() == []

    def test_non_empty(self) -> None:
        ur = UserRoles(user_id="u1", roles=["finance"])
        assert not ur.is_empty
        assert ur.as_filter_list() == ["finance"]
