"""PII detection and masking (Russian context + generic).

Pure-regex implementation — deterministic, no model downloads.
Presidio can be plugged in later as an optional enhancer (ADR-001 §2.9).

Patterns:
    SNILS:    123-456-789 00
    INN:      10 or 12 digits (with optional "ИНН" prefix)
    Passport: 1234 567890
    Phone:    +7 (999) 123-45-67 / 8-999-123-45-67
    Email:    user@example.com
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_PATTERNS: dict[str, re.Pattern[str]] = {
    "SNILS": re.compile(r"\b\d{3}-\d{3}-\d{3}[ -]\d{2}\b"),
    "INN": re.compile(r"\bИНН[:\s]*(\d{10}|\d{12})\b", re.IGNORECASE),
    "INN_BARE": re.compile(r"\b(\d{12})\b"),  # 12-digit bare ИНН (физлица)
    "PASSPORT": re.compile(r"\b\d{4}\s?\d{6}\b"),
    "PHONE": re.compile(r"(?:\+7|8)[\s\-]?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}\b"),
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
}


@dataclass(frozen=True)
class PiiHit:
    kind: str
    value: str
    start: int
    end: int


def scan_pii(text: str) -> list[PiiHit]:
    """Find PII matches in text. Returns list sorted by position."""
    hits: list[PiiHit] = []
    for kind, pat in _PATTERNS.items():
        for m in pat.finditer(text):
            # For INN with prefix, capture group is the digits
            value = m.group(1) if m.lastindex else m.group(0)
            hits.append(PiiHit(kind=kind, value=value, start=m.start(), end=m.end()))
    hits.sort(key=lambda h: h.start)
    return hits


def mask_pii(text: str) -> tuple[str, list[PiiHit]]:
    """Replace PII with [PII:<KIND>] placeholders.

    Returns:
        (masked_text, hits)
    """
    hits = scan_pii(text)
    if not hits:
        return text, []

    # Apply replacements right-to-left so offsets stay valid
    out = text
    for h in reversed(hits):
        out = out[: h.start] + f"[PII:{h.kind}]" + out[h.end :]
    return out, hits
