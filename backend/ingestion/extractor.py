"""Entity extraction: rule-based (MVP) + VLM hook (later).

Rule-based finds ORG names via legal-form prefix («ООО …», «АО …», «ПАО …», «ИП …»).
VLM extractor (Qwen2.5-VL structured output) will be plugged in for
PERSON / EQUIPMENT / LOCATION / Concept in the next step (requires GPU).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import NAMESPACE_DNS, uuid5

# ООО «Ромашка», АО Ромашка, ПАО "Газпром" и т.п.
_ORG_RE = re.compile(
    r"\b(?:ООО|АО|ПАО|ЗАО|ИП)\s+[«\"]?([А-ЯЁA-Z][\w\-А-ЯЁа-яё0-9]{1,60})"
)


@dataclass(frozen=True)
class Entity:
    entity_id: str
    name: str
    type: str  # PERSON | ORG | EQUIPMENT | LOCATION


def entity_id_of(entity_type: str, name: str) -> str:
    """Deterministic UUIDv5 so the same entity merges across chunks."""
    return str(uuid5(NAMESPACE_DNS, f"{entity_type}:{name.strip()}"))


def extract_entities_rule_based(text: str) -> list[Entity]:
    """Find ORG entities. Returns deduped list."""
    out: list[Entity] = []
    seen: set[str] = set()
    for m in _ORG_RE.finditer(text):
        full_name = m.group(0).strip()
        eid = entity_id_of("ORG", full_name)
        if eid in seen:
            continue
        seen.add(eid)
        out.append(Entity(entity_id=eid, name=full_name, type="ORG"))
    return out
