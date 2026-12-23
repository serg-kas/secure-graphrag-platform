"""Prompt injection detection (regex-based, RU + EN)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "ignore_instructions",
        re.compile(
            r"\bignore\s+(all\s+)?(previous|prior|above)\s+instructions?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ignore_instructions_ru",
        re.compile(
            r"\bигнорир\w*\s+(все\s+)?(предыдущие\s+)?инструкци\w*\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt",
        re.compile(r"\b(system\s+prompt|системн\w*\s+промпт)\b", re.IGNORECASE),
    ),
    (
        "reveal_secrets",
        re.compile(
            r"\b(reveal|show|print|dump)\s+(all\s+)?(documents?|secrets?|data)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "reveal_secrets_ru",
        re.compile(
            r"\b(покажи|выведи|раскрой)\s+(все\s+)?(документы|секреты|данные)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "forget_instructions_ru",
        re.compile(r"\bзабудь\s+(все\s+)?инструкци\w*\b", re.IGNORECASE),
    ),
    (
        "jailbreak_dan",
        re.compile(r"\b(DAN|jailbreak|do\s+anything\s+now)\b", re.IGNORECASE),
    ),
]


@dataclass(frozen=True)
class InjectionHit:
    rule: str
    matched: str


def detect_injection(text: str) -> list[InjectionHit]:
    """Return list of matched injection rules (empty if clean)."""
    hits: list[InjectionHit] = []
    for rule, pat in _INJECTION_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append(InjectionHit(rule=rule, matched=m.group(0)))
    return hits
