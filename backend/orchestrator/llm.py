"""LLM client: vLLM (OpenAI-compatible) + EchoLLM fallback for no-GPU."""

from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from shared.config import Settings
from shared.logging import get_logger

_log = get_logger(__name__)

# Regex to extract cited chunk_ids from LLM answer: [chunk_id] or [node_id]
_CITATION_RE = re.compile(r"\[([0-9a-fA-F\-]{8,36})\]")

_SYSTEM_PROMPT = """Ты — ассистент по корпоративным знаниям. Отвечай на русском языке.
Используй ТОЛЬКО предоставленный контекст. Если ответа в контексте нет — напиши «Недостаточно информации».
В каждом утверждении указывай источник в квадратных скобках: [chunk_id].
Не придумывай источники, которых нет в контексте."""


@dataclass
class GenerateResult:
    answer: str
    used_chunk_ids: list[str]
    used_node_ids: list[str]
    model: str


class EchoLLM:
    """Deterministic fallback: answers from context without a real model.

    Used when vLLM is unavailable (e.g. no-GPU dev/demo).
    Produces citations so guard_out citation check passes.
    """

    model = "echo-fallback"

    def generate(
        self,
        query: str,
        context: list[dict],
        roles: list[str],
    ) -> GenerateResult:
        if not context:
            return GenerateResult(
                answer="Недостаточно информации: в доступных документах ничего не найдено.",
                used_chunk_ids=[],
                used_node_ids=[],
                model=self.model,
            )

        chunk_ids: list[str] = []
        node_ids: list[str] = []
        parts: list[str] = [f"[ECHO] Вопрос: {query}", "", "Найдено в контексте:"]

        for item in context[:5]:
            item_id = item.get("id", "")
            item_type = item.get("type", "chunk")
            text = item.get("text", "")[:200].replace("\n", " ")
            parts.append(f"- [{item_id}] {text}")
            if item_type == "chunk" and item_id:
                chunk_ids.append(item_id)
            elif item_type == "entity" and item_id:
                node_ids.append(item_id)

        parts.append("")
        parts.append(
            "Это fallback-ответ (vLLM недоступен). "
            "Ссылки на источники: " + ", ".join(f"[{i}]" for i in (chunk_ids + node_ids)[:5])
        )

        return GenerateResult(
            answer="\n".join(parts),
            used_chunk_ids=chunk_ids,
            used_node_ids=node_ids,
            model=self.model,
        )


class VllmClient:
    """OpenAI-compatible client for vLLM."""

    def __init__(
        self,
        url: str,
        model: str,
        timeout: float = 120.0,
    ) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def _build_prompt(self, query: str, context: list[dict]) -> list[dict[str, str]]:
        ctx_lines: list[str] = []
        for item in context:
            item_id = item.get("id", "?")
            text = item.get("text", "")
            ctx_lines.append(f"[chunk_id: {item_id}]\n{text}")
        context_block = "\n\n---\n\n".join(ctx_lines) if ctx_lines else "(контекст пуст)"
        user_msg = f"Контекст:\n{context_block}\n\nВопрос: {query}"
        return [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ]

    def generate(
        self,
        query: str,
        context: list[dict],
        roles: list[str],
    ) -> GenerateResult:
        messages = self._build_prompt(query, context)
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                f"{self.url}/v1/chat/completions",
                json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0.1,
                    "max_tokens": 512,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        answer = data["choices"][0]["message"]["content"].strip()
        cited = _CITATION_RE.findall(answer)
        # Dedup, keep order
        seen: set[str] = set()
        chunk_ids: list[str] = []
        for cid in cited:
            if cid not in seen:
                seen.add(cid)
                chunk_ids.append(cid)
        return GenerateResult(
            answer=answer,
            used_chunk_ids=chunk_ids,
            used_node_ids=[],
            model=self.model,
        )


def make_llm(settings: Settings) -> VllmClient | EchoLLM:
    """Try vLLM, fall back to EchoLLM."""
    try:
        probe = httpx.get(f"{settings.vllm_url}/v1/models", timeout=3.0)
        probe.raise_for_status()
        return VllmClient(
            url=settings.vllm_url,
            model=settings.vllm_model,
            timeout=settings.vllm_timeout_s,
        )
    except Exception as exc:  # noqa: BLE001
        _log.warning("vLLM unavailable (%s) — using EchoLLM fallback", exc)
        return EchoLLM()
