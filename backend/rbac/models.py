"""RBAC domain models (ADR-003)."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class Role(str):
    """Role name. Must match `roles.name` in PostgreSQL and `acl_tags` values.

    Known roles are seeded in infra/postgres/init/001_schema.sql:
        employee, finance, hr, admin, viewer
    """

    # Not enforced at type level — arbitrary role names allowed (dynamic RBAC),
    # but seed values are documented for reference.
    KNOWN: tuple[str, ...] = ("employee", "finance", "hr", "admin", "viewer")


class UserRoles(BaseModel):
    """Roles attached to an authenticated user (from verified JWT)."""

    user_id: str = Field(..., description="User identifier")
    roles: list[str] = Field(default_factory=list, description="Role names")

    @field_validator("roles")
    @classmethod
    def _dedup_roles(cls, v: list[str]) -> list[str]:
        # Strip whitespace, drop empties, dedup preserving order
        seen: set[str] = set()
        out: list[str] = []
        for r in v:
            r = r.strip()
            if r and r not in seen:
                seen.add(r)
                out.append(r)
        return out

    @property
    def is_empty(self) -> bool:
        return not self.roles

    def as_filter_list(self) -> list[str]:
        """Roles for Qdrant `MatchAny` / Cypher `$user_roles`."""
        return list(self.roles)
