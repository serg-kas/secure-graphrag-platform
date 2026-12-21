# ADR-004: LangGraph — состояния, узлы, циклы, checkpointer

| Поле | Значение |
|---|---|
| **Статус** | Accepted |
| **Дата** | 2026-12-21 |
| **Автор** | Platform Engineer & AI Architect |
| **Контекст** | Курсовой проект `secure-graphrag-platform` |
| **Связанные ADR** | 0001 (стек), 0002 (GraphRAG), 0003 (RBAC) |

---

## 1. Контекст и ограничения

Задание требует **Stateful-агента с циклами и условными переходами**, а не
линейную цепочку. Дополнительно:

| Ограничение | Следствие для оркестратора |
|---|---|
| **GraphRAG** | Нужны узлы retrieve → graph expand → rerank, возможен повторный retrieval |
| **RBAC** | Фильтр должен применяться **до** retrieval и на каждом шаге, а не один раз |
| **Мультимодальность** | Агент должен уметь вызывать VLM/OCR-инструменты |
| **7B LLM ненадёжна** | Нужны циклы «сгенерировал → проверил → переделал» и guardrails |
| **Демо на 4060 Ti 16GB** | Оркестратор не должен требовать отдельного тяжёлого сервиса |
| **Наблюдаемость** | Каждый шаг агента должен быть виден в трейсе (Jaeger) |
| **Streaming** | Ответ должен стримиться пользователю |
| **Air-gapped** | Никаких внешних SaaS-оркестраторов |

Ключевой принцип: **Control Plane (агент) отделён от Data Plane (Qdrant, Neo4j,
vLLM)** — это критический критерий архитектуры.

---

## 2. Рассматриваемые варианты

### 2.1. Оркестратор

| Критерий | **LangGraph** | LlamaIndex Workflows | LangChain Chains |
|---|---|---|---|
| Модель управления | Граф узлов/рёбер над общим state | Событийная: шаги подписываются на события | Линейная цепочка |
| Явный state | ✅ TypedDict, reducers | 🟡 Через `Context`, по умолчанию stateless | ❌ |
| Циклы и ветвления | ✅ Conditional edges | ✅ Через события | ❌ |
| Персистентность | ✅ Checkpointer (SQLite/Postgres) | 🟡 Context snapshots + плагины | ❌ |
| Human-in-the-loop | ✅ Interrupts на базе checkpoints | ✅ input-required events | ❌ |
| Time travel / replay | ✅ `get_state_history`, fork | 🟡 Ограниченно | ❌ |
| Наблюдаемость | ✅ LangSmith tracing, граф-визуализация | 🟡 Instrumentation hooks | 🟡 |
| Зрелость | ✅ Stable 1.x, LTS | 🟡 Workflows 1.0 (2025), 2.x | ✅ |
| Соответствие «не линейные скрипты» | ✅ | ✅ | ❌ |

**Решение:** **LangGraph**. Аргументы:

- **Явный граф** — control flow виден до выполнения, его можно отрендерить и
  показать на защите.
- **Checkpointer** — нативная персистентность состояния, закрывает ER-модель
  (история сессий) и fault tolerance.
- **Interrupts** — human-in-the-loop на базе тех же checkpoint.
- **Time travel** — воспроизводимость для отладки и демо.
- **Зрелость** — stable 1.x с LTS, в отличие от Workflows 1.0 (2025).

**Отклонено:** LlamaIndex Workflows — сильный вариант для event-driven
пайплайнов и retrieval-heavy приложений, но state по умолчанию неявный, а
персистентность и HITL менее зрелые. LangChain Chains — линейны, прямо запрещены
заданием.

### 2.2. Checkpointer

| Вариант | Плюсы | Минусы | Вывод |
|---|---|---|---|
| `InMemorySaver` | Ноль настройки | Теряется при рестарте; не для демо с перезапуском | ❌ |
| **`SqliteSaver` / `AsyncSqliteSaver`** | Файл, ноль инфраструктуры, переживает рестарт | Не для多 реплик | ✅ **Демо** |
| **`PostgresSaver` / `AsyncPostgresSaver`** | Production-класс, async, используется в LangSmith | Нужен Postgres | ✅ **Production** |
| MongoDB / DynamoDB / CosmosDB | Горизонтальное масштабирование | Лишняя инфраструктура для MVP | ❌ |

**Решение:** **SqliteSaver** для демо (один файл, переживает перезапуск
процесса), **PostgresSaver** — целевой production-вариант. `InMemorySaver`
допустим только в unit-тестах.

### 2.3. Durability mode

| Режим | Поведение | Когда использовать |
|---|---|---|
| `"exit"` | Чекпоинт только при завершении/ошибке/interrupt | Максимальная производительность, но нет восстановления после краша |
| **`"async"`** | Чекпоинт пишется асинхронно во время следующего шага | **Default для демо** — баланс |
| `"sync"` | Чекпоинт коммитится **до** следующего шага | Критичные шаги (RBAC-проверка, выдача ответа) |

**Решение:** `"async"` по умолчанию; `"sync"` — для узлов, где потеря состояния
недопустима (например, после RBAC-фильтра и перед генерацией). В ADR
фиксируем: **durability — параметр вызова, а не глобальная константа**.

---

## 3. Решение

**LangGraph `StateGraph` с явной схемой состояния, условными переходами,
циклом ReAct/Plan-and-Solve и checkpointer.**

### 3.1. Схема состояния (State Schema)

```python
from typing import Annotated, Literal, TypedDict
from langgraph.graph.message import add_messages
from langchain_core.messages import AnyMessage

class AgentState(TypedDict):
    # Диалог (reducer: append/update by ID)
    messages: Annotated[list[AnyMessage], add_messages]

    # Контекст запроса
    user_id: str
    roles: list[str]
    query: str

    # Результаты retrieval (перезаписываются на каждом шаге)
    vector_hits: list[dict]
    graph_nodes: list[dict]
    graph_edges: list[dict]
    reranked_context: list[dict]

    # Управление циклом
    plan: list[str]
    iteration: int
    max_iterations: int
    next_action: Literal["retrieve", "graph_expand", "generate", "reflect", "end"]

    # Безопасность
    guardrails_input_ok: bool
    guardrails_output_ok: bool
    denied_ids: list[str]

    # Объяснимость
    used_chunk_ids: list[str]
    used_node_ids: list[str]
    citations: list[dict]
```

**Правила:**

- `messages` — единственное поле с reducer `add_messages`; всё остальное —
  **last-write-wins**, чтобы узлы могли перезаписывать промежуточные результаты.
- `roles` **не** извлекаются из состояния для RBAC-решений: RBAC-фильтр читает
  роли из **проверенного JWT** на каждом retrieval. Состояние может быть
  подменено/устареть — это не граница безопасности (см. §6).
- `denied_ids` — для аудита и отладки, не для логики доступа.
- `max_iterations` — жёсткий предел цикла, чтобы 7B не зациклилась.

### 3.2. Граф узлов

```
START
  → guardrails_in          # PII, prompt injection
  → plan                   # Plan-and-Solve: декомпозиция запроса
  → retrieve               # Qdrant top-K + RBAC pre-filter
  → graph_expand           # Neo4j 1–2 hop + RBAC на каждом узле
  → rerank                 # bge-reranker-v2-m3
  → generate               # vLLM (Qwen2.5-VL)
  → guardrails_out         # citation check, PII, утечки
  → END
```

**Условные переходы и цикл:**

```
plan → (next_action == "retrieve") → retrieve
retrieve → graph_expand → rerank → generate
generate → should_continue?
    ├─ "reflect" → reflect → (next_action == "retrieve") → retrieve   # цикл
    ├─ "tool"    → tools → generate                                   # ReAct
    └─ "end"     → guardrails_out → END
```

### 3.3. Узлы и их ответственность

| Узел | Что делает | Checkpoint boundary? |
|---|---|---|
| `guardrails_in` | PII-детекция, prompt injection, нормализация запроса | ✅ |
| `plan` | Декомпозиция запроса (Plan-and-Solve), выбор `next_action` | ✅ |
| `retrieve` | Qdrant top-K **с RBAC pre-filter** | ✅ |
| `graph_expand` | Neo4j 1–2 hop **с фильтром на каждом узле** | ✅ |
| `rerank` | Cross-encoder, top_n=8 | ✅ |
| `generate` | Вызов vLLM, streaming | ✅ |
| `reflect` | Проверка достаточности контекста, решение о повторе | ✅ |
| `tools` | Вызов инструментов (OCR, calculator, graph_query) | ✅ |
| `guardrails_out` | Citation check, PII, проверка `used_*_ids` | ✅ |

**Правило выбора узла:** узел — это **граница чекпоинта и ретрая**, а также
точка, где граф может пойти по другой ветке. Детерминированную работу
(парсинг, фиксированный tool chain) не нужно дробить на узлы без необходимости.

### 3.4. Условные переходы (пример)

```python
def should_continue(state: AgentState) -> Literal["reflect", "tools", "end"]:
    if state["iteration"] >= state["max_iterations"]:
        return "end"
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    if not state["reranked_context"]:
        return "reflect"        # пустой контекст → попробовать ещё раз
    return "end"

builder.add_conditional_edges(
    "generate",
    should_continue,
    {"reflect": "reflect", "tools": "tools", "end": "guardrails_out"},
)
```

**Рекомендация:** всегда передавать `path_map` явно — это документирует все
маршруты и ловит опечатки на этапе компиляции.

### 3.5. Цикл ReAct / Plan-and-Solve

- **Plan-and-Solve** на узле `plan`: декомпозиция на подзадачи, `next_action`.
- **ReAct** на связке `generate ↔ tools`: модель решает, вызвать ли инструмент,
  результат возвращается в `messages`, цикл продолжается до финального ответа.
- **Жёсткий предел:** `max_iterations` (например, 5) — защита от зацикливания
  7B и от раздувания latency.

---

## 4. Checkpointer и персистентность

### 4.1. Thread и thread_id

- **`thread_id` = `session_id`**, генерируется на стороне API и **привязан к
  `user_id`**.
- Checkpointer использует `thread_id` как первичный ключ; без него нельзя
  сохранить состояние или возобновить выполнение после interrupt.
- **Правило безопасности:** `thread_id` должен быть непредсказуемым (UUID) и
  проверяться на принадлежность `user_id` **до** загрузки состояния. Иначе
  возможен cross-user доступ к чужой истории.

### 4.2. Checkpoint namespace

Каждый чекпоинт имеет `checkpoint_ns`, идентифицирующий граф/подграф. Для
вложенных графов (subgraph) namespace наследуется от родителя; не передавайте
родительский `thread_id` дочернему графу вручную — это создаёт новую линию
чекпоинтов и может сломать resume.

### 4.3. Что сохраняется и что нет

- Checkpointer сохраняет **весь state** на границе каждого super-step.
- **Риск:** `vector_hits`, `graph_nodes`, `reranked_context` могут содержать
  текст секретных чанков. Это **не должно** бесконечно храниться в чекпоинтах.
- **Митигация:**
  - Не класть в state сырой текст секретных чанков дольше, чем нужно; после
    `generate` очищать `reranked_context` (или хранить только `chunk_id`).
  - Шифрование чекпоинтов через `EncryptedSerializer` (AES, ключ из Vault).
  - Retention policy: периодическая очистка старых чекпоинтов.
  - **Checkpointer — не граница безопасности.** RBAC-фильтр применяется на
    каждом retrieval, даже если состояние уже загружено из чекпоинта.

### 4.4. Восстановление и time travel

- `get_state(config)` — текущее состояние.
- `get_state_history(config)` — история чекпоинтов.
- `update_state` / fork — изменить состояние и продолжить с новой ветки.
- **Использование в проекте:** отладка «почему агент пошёл в reflect»,
  воспроизведение инцидента на демо.

### 4.5. Идемпотентность и повторное выполнение

- Чекпоинт сохраняется на границе **super-step**, а не внутри функции узла.
  После interrupt/retry узел **перезапускается с начала**.
- Побочные эффекты до точки паузы выполнятся повторно. **Требование:** узлы с
  side effects (запись в аудит, вызов инструментов) должны быть идемпотентными —
  upsert, idempotency key, read-before-write.

---

## 5. Streaming и interrupt

### 5.1. Streaming

- `graph.stream(..., stream_mode=["messages", "updates"])` — токены LLM и
  обновления состояния в одном потоке.
- API-слой транслирует это в **SSE/WebSocket** для фронтенда.
- **Важно:** streaming не отменяет `guardrails_out` — финальный ответ проходит
  проверку **до** отправки последнего чанка (или чанки буферизуются до
  проверки).

### 5.2. Human-in-the-loop (опционально)

- `interrupt()` в узле → граф останавливается, состояние сохраняется в
  checkpointer.
- Возобновление: `Command(resume=...)`.
- **В проекте:** кандидат на развитие — подтверждение пользователем вызова
  «опасного» инструмента (например, запрос к секретному сегменту графа).

---

## 6. RBAC и оркестратор (критично)

| Принцип | Реализация |
|---|---|
| **RBAC-фильтр — на каждом retrieval** | Узлы `retrieve` и `graph_expand` читают `roles` из проверенного JWT, а не из state |
| **State не является границей безопасности** | Даже если `roles` в state подменены, фильтр в Qdrant/Neo4j использует JWT |
| **Checkpointer не хранит секреты бесконечно** | Очистка `reranked_context` после `generate`, шифрование, retention |
| **`thread_id` привязан к `user_id`** | Проверка владельца до `get_state` |
| **Output guardrail — обязательный узел** | `guardrails_out` проверяет, что `used_*_ids ⊆ разрешённое множество` |
| **Аудит** | Каждый узел пишет span в OTel; `audit_logs` — `user_id`, `roles`, `retrieved_ids`, `denied_ids` |

**Анти-паттерн:** «один раз проверили RBAC в начале сессии, дальше доверяем
state». Это недопустимо — права могут измениться, state может быть подменён.

---

## 7. Наблюдаемость

- **OTel span на каждый узел** (`plan`, `retrieve`, `graph_expand`, `rerank`,
  `generate`, `guardrails_out`) с атрибутами: `iteration`, `next_action`,
  `roles`, `retrieved_count`, `denied_count`.
- **Jaeger** — полный трейс запроса: видно, куда пошёл граф, сколько было
  итераций, где сработал фильтр.
- **Prometheus-метрики:** `agent_iterations_total`, `agent_reflect_total`,
  `agent_tool_calls_total`, `agent_latency_p95`.
- **LangSmith** — опционально, self-hosted, для детальных трейсов LLM.

---

## 8. Последствия и риски

| Риск | Митигация |
|---|---|
| Зацикливание 7B | `max_iterations` + `should_continue` с жёстким условием выхода |
| Раздувание state (чекпоинты растут) | Очистка `reranked_context`, retention policy, `DeltaChannel` (beta) для append-heavy каналов |
| Утечка через чекпоинт | Шифрование, retention, не хранить сырой текст секретных чанков |
| Cross-user доступ через `thread_id` | UUID + проверка владельца до `get_state` |
| Неидемпотентные side effects при retry | Idempotency keys, upsert, read-before-write |
| Дрейф схемы state | Pydantic/TypedDict + версионирование, миграции |
| Streaming до guardrails | Буферизация финального чанка до проверки `guardrails_out` |

---

## 9. Тест-кейсы

### TC-01: Условный переход и цикл

- Запрос, который требует повторного retrieval (пустой первый контекст).
- Ожидание: `generate → reflect → retrieve` (цикл), `iteration` увеличился,
  финальный ответ получен за ≤ `max_iterations`.

### TC-02: Жёсткий предел итераций

- Симуляция «зацикливания» (контекст всегда пуст).
- Ожидание: после `max_iterations` граф завершается, ответ — корректный отказ,
  не бесконечный цикл.

### TC-03: Checkpointer переживает рестарт

- `SqliteSaver`, выполнить запрос, перезапустить процесс, запросить
  `get_state(thread_id)`.
- Ожидание: состояние на месте, история доступна.

### TC-04: RBAC на каждом retrieval (связь с ADR-003)

- User B, секретный документ, 2-hop граф.
- Ожидание: `retrieve` и `graph_expand` фильтруют на каждом шаге, даже если
  state загружен из чекпоинта; `denied_ids` содержит отсечённое.

### TC-05: `thread_id` чужого пользователя

- User A пытается загрузить состояние по `thread_id` User B.
- Ожидание: 403/404, состояние не загружается.

### TC-06: Output guardrail

- Симуляция «галлюцинации» `chunk_id` вне разрешённого множества.
- Ожидание: `guardrails_out` блокирует ответ или вырезает ссылку.

### TC-07: Streaming + guardrails

- Запрос со стримингом.
- Ожидание: токены идут потоком, но финальный ответ не отправлен, пока
  `guardrails_out` не подтвердил корректность.

---

## 10. Что будет дополнено после замеров

- [ ] Среднее число итераций на запрос (демо-корпус)
- [ ] Latency overhead чекпоинтов (`async` vs `sync`)
- [ ] Размер чекпоинта на запрос (байты)
- [ ] Подтверждение TC-01…TC-07
- [ ] Проверка retention policy на демо-корпусе

---

## 11. Ссылки

- [ADD](../ADD.md)
- [ADR-001: Стек](0001-stack-selection.md)
- [ADR-002: GraphRAG vs vector-only](0002-graphrag.md)
- [ADR-003: RBAC](0003-rbac.md)
- [ADR-005: Модель](0005-model.md)
