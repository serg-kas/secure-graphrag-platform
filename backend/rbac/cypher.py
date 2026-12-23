"""Neo4j Cypher filter for RBAC (ADR-003 §6).

Key invariant: the RBAC filter must be applied to **every node on the path**,
not just the seed node. Otherwise a 2-hop traversal can leak a secret node
reachable from a permitted one.

Condition (per path):
    all(x IN nodes(path) WHERE any(r IN $user_roles WHERE r IN x.acl_tags))

Semantics:
    acl_tags ∩ user_roles ≠ ∅   for every node in the path

Fail-closed:
    empty roles → no path matches (because `any(r IN [] ...)` is always false)
"""

from __future__ import annotations

# Reusable Cypher fragment: filter on every node of a matched path.
# Insert after `MATCH path = ...` with parameter `$user_roles`.
GRAPH_PATH_FILTER_TEMPLATE = """
WHERE all(x IN nodes(path)
          WHERE any(r IN $user_roles WHERE r IN x.acl_tags))
""".strip()


def build_graph_params(roles: list[str] | None) -> dict[str, list[str]]:
    cleaned = []
    seen: set[str] = set()
    for r in roles or []:
        if not isinstance(r, str):
            continue
        r = r.strip()
        if r and r not in seen:
            seen.add(r)
            cleaned.append(r)
    return {"user_roles": cleaned}


def build_seed_entities_match(roles: list[str] | None) -> str:
    """Cypher fragment filtering seed Entity by RBAC.

    Use right after `MATCH (e:Entity) WHERE e.name IN $seed_entities`:

        MATCH (e:Entity)
        WHERE e.name IN $seed_entities
          AND any(r IN $user_roles WHERE r IN e.acl_tags)
        MATCH path = (e)-[:RELATED_TO*1..$max_hops]-(n)
        <GRAPH_PATH_FILTER_TEMPLATE>
        RETURN path

    Returns the `AND ...` clause to append to the seed `WHERE`.
    """
    # Just the fragment; caller concatenates with existing WHERE.
    return "AND any(r IN $user_roles WHERE r IN e.acl_tags)"
