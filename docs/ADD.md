# Architecture Description Document (ADD)

| Поле | Значение |
|---|---|
| **Проект** | secure-graphrag-platform |
| **Статус** | Draft (L1–L2 готовы, L3/Deployment/Sequence/ER/DataFlow — в наполнении) |
| **Дата** | 2026-12-21 |
| **Автор** | Platform Engineer & AI Architect |
| **Связанные ADR** | 0001 (стек), 0002 (GraphRAG), 0003 (RBAC), 0004 (LangGraph), 0005 (модель) |

---

## 1. Назначение и область

Документ описывает архитектуру **MVP корпоративной интеллектуальной платформы**
для анализа знаний из неструктурированных данных (сканы, чертежи, сложные PDF)
в закрытом контуре. Платформа объединяет:

- **GraphRAG** — векторный поиск (Qdrant) + граф знаний (Neo4j) + гибридный
  retrieval с rerank (ADR-002).
- **RBAC** — разграничение доступа на уровне чанков/узлов, встроенное в
  retrieval-конвейер (ADR-003).
- **Агентную оркестрацию** — LangGraph, stateful, циклы, checkpointer (ADR-004).
- **Мультимодальность** — Qwen2.5-VL-7B-Instruct-AWQ для понимания сканов и
  чертежей (ADR-005).

Документ следует модели **C4** (Context → Container → Component → Code) и
дополняется специализированными диаграммами: Deployment, Sequence, ER,
Data Flow.

---

## 2. Ограничения и архитектурные принципы

| Ограничение | Следствие |
|---|---|
| **Air-gapped / on-premise** | Нет исходящих соединений в интернет; внешние API (OpenAI/Anthropic) запрещены |
| **Мультимодальность** | Нужна VLM, а не только текстовая LLM + OCR |
| **GraphRAG обязателен** | Vector DB + Graph DB + гибридный retrieval |
| **RBAC на уровне чанков/узлов** | Pre-filter в Qdrant и Neo4j, фильтр на каждом hop |
| **Stateful-агент** | LangGraph, не линейные цепочки |
| **Демо-железо: RTX 4060 Ti 16GB** | Qwen2.5-VL-7B-AWQ, конкурентность 1–2 |
| **Наблюдаемость** | OTel-трейсы + Prometheus-метрики |

**Ключевые принципы:**

1. **Control Plane отделён от Data Plane.** Оркестрация (агент, guardrails)
   не смешивается с хранением и инференсом (БД, vLLM).
2. **RBAC встроен в retrieval, а не прикручен сбоку.** Фильтр применяется
   **до** попадания данных в LLM.
3. **Fail-closed.** Пустой `acl_tags` = доступ только `admin`.
4. **State не является границей безопасности.** RBAC-фильтр читает роли из
   проверенного JWT на каждом retrieval (ADR-004 §6).
5. **Всё локально.** Ни одного внешнего API.

---

## 3. C4 Level 1 — System Context

### 3.1. Диаграмма

```mermaid
C4Context
    title System Context — secure-graphrag-platform (C4 L1)

    Person(employee, "Сотрудник", "Задаёт вопросы по корпоративным знаниям, получает streaming-ответы")
    Person(admin, "Администратор", "Управляет пользователями, ролями, индексацией")
    Person(security, "Служба безопасности", "Аудит запросов и доступа к данным")

    System(platform, "secure-graphrag-platform", "On-premise мультимодальная GraphRAG-платформа: RBAC, LangGraph, Qwen2.5-VL")

    System_Ext(ad, "Active Directory / LDAP", "Учётные записи, группы, роли")
    System_Ext(fileshare, "Файловые хранилища", "SMB / NFS / SFTP: сканы, чертежи, PDF")
    System_Ext(erp, "ERP", "Корпоративные документы, справочники")
    System_Ext(crm, "CRM", "Клиентские данные, договоры")
    System_Ext(siem, "SIEM", "Аудит безопасности (Wazuh / MaxPatrol)")

    Rel(employee, platform, "Запросы, streaming ответы", "HTTPS / SSE")
    Rel(admin, platform, "Управление", "HTTPS")
    Rel(security, platform, "Аудит", "HTTPS")
    Rel(platform, ad, "Аутентификация, синхронизация ролей", "LDAPS")
    Rel(platform, fileshare, "Чтение документов", "SMB / NFS / SFTP")
    Rel(platform, erp, "Чтение документов и справочников", "REST / OData")
    Rel(platform, crm, "Чтение документов", "REST")
    Rel(platform, siem, "Экспорт логов аудита", "Syslog / OTLP")

    UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

> **Важно:** ERP, CRM, файловые хранилища и AD — это **внутренние корпоративные
> системы** в корпоративной сети, а не внешние интернет-сервисы. Air-gap
> означает отсутствие выхода в интернет; интеграция с внутренними системами
> разрешена и требуется заданием.

### 3.2. Акторы

| Актор | Роль | Каналы |
|---|---|---|
| **Сотрудник** | Задаёт вопросы, получает ответы со ссылками на источники | Web UI (HTTPS/SSE) |
| **Администратор** | Управляет пользователями, ролями, запускает индексацию | Web UI / CLI |
| **Служба безопасности** | Просматривает аудит, контролирует доступ | Web UI / SIEM |

### 3.3. Внешние системы

| Система | Что даёт платформе | Протокол | Направление |
|---|---|---|---|
| **Active Directory / LDAP** | Учётные записи, группы, роли | LDAPS | Платформа → AD |
| **Файловые хранилища** | Сканы, чертежи, PDF | SMB / NFS / SFTP | Платформа → хранилище |
| **ERP** | Документы, справочники | REST / OData | Платформа → ERP |
| **CRM** | Клиентские данные, договоры | REST | Платформа → CRM |
| **SIEM** | Приём логов аудита | Syslog / OTLP | Платформа → SIEM |

### 3.4. Ключевые взаимодействия (L1)

1. **Аутентификация:** сотрудник входит через Web UI → платформа проверяет
   учётные данные через AD/LDAP → выдаёт локальный JWT с `roles[]`.
2. **Ingestion (офлайн):** платформа читает документы из файловых хранилищ,
   ERP, CRM → парсит → строит граф и векторный индекс.
3. **Запрос (онлайн):** сотрудник задаёт вопрос → платформа выполняет
   RBAC-фильтрованный GraphRAG-retrieval → генерирует ответ → стримит.
4. **Аудит:** каждый запрос и использованные источники → `audit_logs` →
   экспорт в SIEM.

---

## 4. C4 Level 2 — Container

### 4.1. Разделение Control Plane / Data Plane (критично)

| Плоскость | Что входит | Ответственность |
|---|---|---|
| **Control Plane** | API Gateway, Auth Service, Orchestrator (LangGraph), Guardrails, Ingestion Service | Оркестрация, безопасность, бизнес-логика, управление потоком запроса |
| **Data Plane** | vLLM, Embedding Service, Reranker, Qdrant, Neo4j, PostgreSQL | Хранение, индексация, инференс, retrieval-примитивы |
| **DMZ** | Frontend, API Gateway (внешний контур) | Приём пользовательского трафика |
| **Observability** | OTel Collector, Jaeger, Prometheus/Grafana | Трейсы, метрики, дашборды |
| **Secrets** | Vault | Секреты, ключи шифрования |

**Правило:** Control Plane **не хранит** данные и **не выполняет** инференс
напрямую — он вызывает Data Plane через локальные API. Data Plane **не знает**
о бизнес-логике и RBAC-политиках — он лишь применяет переданные фильтры.

### 4.2. Диаграмма

```mermaid
C4Container
    title Container Diagram — secure-graphrag-platform (C4 L2)

    Person(employee, "Сотрудник")
    Person(admin, "Администратор")

    System_Boundary(dmz, "DMZ") {
        Container(frontend, "Frontend", "Streamlit / React", "Web UI, streaming ответов (SSE)")
        Container(apigw, "API Gateway", "FastAPI + Nginx", "JWT-валидация, rate limit, маршрутизация")
    }

    System_Boundary(control, "Control Plane") {
        Container(auth, "Auth Service", "FastAPI + LDAP-коннектор", "Выдача JWT, управление users/roles")
        Container(orchestrator, "Orchestrator", "LangGraph + FastAPI", "Stateful-агент, RBAC Enforcer, вызов Data Plane")
        Container(guardrails, "Guardrails", "Presidio + custom", "PII, prompt injection, citation check")
        Container(ingestion, "Ingestion Service", "Python (batch)", "Парсинг, чанкинг, NER/RE, запись в БД")
    }

    System_Boundary(data, "Data Plane") {
        Container(vllm, "LLM Serving", "vLLM + Qwen2.5-VL-7B-AWQ", "Vision + text инференс, streaming")
        Container(embed, "Embedding Service", "bge-m3", "Dense + sparse эмбеддинги")
        Container(rerank, "Reranker", "bge-reranker-v2-m3", "Cross-encoder ранжирование")
        ContainerDb(qdrant, "Vector DB", "Qdrant", "Чанки, векторы, acl_tags")
        ContainerDb(neo4j, "Graph DB", "Neo4j Community", "Сущности, связи, CAN_ACCESS")
        ContainerDb(pg, "Metadata DB", "PostgreSQL", "Users, roles, audit_logs, sessions")
    }

    System_Boundary(obs, "Observability") {
        Container(otel, "OTel Collector", "OpenTelemetry", "Приём трейсов и метрик")
        Container(jaeger, "Jaeger", "Jaeger", "Distributed tracing")
        Container(prom, "Prometheus + Grafana", "Prometheus / Grafana", "Метрики токенов/сек, latency, RPS")
    }

    Container(vault, "Vault", "HashiCorp Vault", "Секреты, ключи шифрования")

    Rel(employee, frontend, "HTTPS")
    Rel(admin, frontend, "HTTPS")
    Rel(frontend, apigw, "HTTPS / SSE")
    Rel(apigw, auth, "Валидация JWT, refresh")
    Rel(apigw, orchestrator, "Запрос пользователя")
    Rel(orchestrator, guardrails, "Input / Output проверки")
    Rel(orchestrator, embed, "Эмбеддинг запроса")
    Rel(orchestrator, qdrant, "Vector search + RBAC pre-filter")
    Rel(orchestrator, neo4j, "Graph query + RBAC на каждом hop")
    Rel(orchestrator, rerank, "Rerank контекста")
    Rel(orchestrator, vllm, "Генерация ответа (streaming)")
    Rel(orchestrator, pg, "Сессии, аудит")
    Rel(ingestion, vllm, "NER/RE из чанков")
    Rel(ingestion, embed, "Эмбеддинг чанков")
    Rel(ingestion, qdrant, "Upsert чанков")
    Rel(ingestion, neo4j, "MERGE узлов и рёбер")
    Rel(ingestion, pg, "Метаданные документов")
    Rel(apigw, vault, "Секреты")
    Rel(orchestrator, vault, "Ключи шифрования")
    Rel(apigw, otel, "Трейсы")
    Rel(orchestrator, otel, "Трейсы")
    Rel(otel, jaeger, "Трейсы")
    Rel(otel, prom, "Метрики")

    UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="2")
```

### 4.3. Контейнеры: описание

#### DMZ

| Контейнер | Технология | Ответственность | Ключевые интерфейсы |
|---|---|---|---|
| **Frontend** | Streamlit / React | Web UI, streaming ответов, отображение цитат и источников | HTTPS, SSE |
| **API Gateway** | FastAPI + Nginx | JWT-валидация, rate limit, маршрутизация, TLS-терминация | REST, SSE |

#### Control Plane

| Контейнер | Технология | Ответственность | Ключевые интерфейсы |
|---|---|---|---|
| **Auth Service** | FastAPI + LDAP-коннектор | Выдача JWT, управление `users`/`roles`, синхронизация с AD | REST |
| **Orchestrator** | LangGraph + FastAPI | Stateful-агент: plan → retrieve → graph_expand → rerank → generate → guardrails; **RBAC Enforcer** (читает роли из JWT) | REST, SSE |
| **Guardrails** | Presidio + custom | Input: PII, prompt injection. Output: citation check, PII, проверка `used_*_ids` | REST / in-process |
| **Ingestion Service** | Python (batch) | Парсинг PDF/сканов, чанкинг, NER/RE через VLM, запись в Qdrant/Neo4j/PG | CLI / cron / очередь |

#### Data Plane

| Контейнер | Технология | Ответственность | Ключевые интерфейсы |
|---|---|---|---|
| **LLM Serving** | vLLM + Qwen2.5-VL-7B-AWQ | Инференс: vision + text, streaming | OpenAI-совместимый API (локальный) |
| **Embedding Service** | bge-m3 | Dense + sparse эмбеддинги для документов и запросов | REST / in-process |
| **Reranker** | bge-reranker-v2-m3 | Cross-encoder ранжирование контекста | REST / in-process |
| **Vector DB** | Qdrant | Хранение чанков и векторов, payload-фильтры `acl_tags` | gRPC / REST |
| **Graph DB** | Neo4j Community | Хранение сущностей, связей, рёбер `CAN_ACCESS` | Bolt / Cypher |
| **Metadata DB** | PostgreSQL | `users`, `roles`, `permissions`, `audit_logs`, `sessions` | SQL |

#### Observability / Secrets

| Контейнер | Технология | Ответственность |
|---|---|---|
| **OTel Collector** | OpenTelemetry | Приём трейсов и метрик |
| **Jaeger** | Jaeger | Distributed tracing |
| **Prometheus + Grafana** | Prometheus / Grafana | Метрики токенов/сек, latency, RPS |
| **Vault** | HashiCorp Vault (dev) | Секреты, ключи шифрования чекпоинтов |

### 4.4. Поток запроса (L2, кратко)

```
Frontend → API Gateway (JWT) → Orchestrator (LangGraph)
  → Guardrails (input) → Embedding → Qdrant (RBAC pre-filter)
  → Neo4j (RBAC на каждом hop) → Reranker
  → LLM Serving (streaming) → Guardrails (output) → Frontend
```

> Детальный Sequence Diagram (включая цикл ReAct и tool execution) — в
> разделе 6 (в наполнении).

### 4.5. Поток индексации (L2, кратко)

```
Файловое хранилище / ERP / CRM → Ingestion Service
  → парсинг (PyMuPDF, VLM, PaddleOCR fallback)
  → чанкинг → Embedding Service → Qdrant (upsert с acl_tags)
  → VLM (NER/RE, structured output) → Neo4j (MERGE + CAN_ACCESS)
  → Metadata DB (documents, permissions)
```

## 5. C4 Level 3 — Component: внутреннее устройство Агента

> Границы: этот уровень детализирует контейнер **Orchestrator** из C4 L2.
> Всё, что вне — Qdrant, Neo4j, vLLM, Embedding, Reranker, PostgreSQL —
> считается внешними компонентами и показано как `ContainerDb`/`Component_Ext`.

### 5.1. Диаграмма компонентов

```mermaid
C4Component
    title Component Diagram — Orchestrator (C4 L3)

    Container_Ext(apigw, "API Gateway", "FastAPI + Nginx", "JWT, маршрутизация")
    ContainerDb_Ext(qdrant, "Vector DB", "Qdrant", "Чанки, векторы, acl_tags")
    ContainerDb_Ext(neo4j, "Graph DB", "Neo4j", "Сущности, связи, CAN_ACCESS")
    ContainerDb_Ext(vllm, "LLM Serving", "vLLM", "Qwen2.5-VL, streaming")
    ContainerDb_Ext(embed, "Embedding", "bge-m3", "Dense + sparse")
    ContainerDb_Ext(rerank, "Reranker", "bge-reranker-v2-m3", "Cross-encoder")
    ContainerDb_Ext(pg, "Metadata DB", "PostgreSQL", "audit_logs, sessions")

    Container_Boundary(orchestrator, "Orchestrator (LangGraph)") {
        Component(req_handler, "Request Handler", "FastAPI endpoint", "Приём запроса, извлечение JWT, инициализация AgentState")
        Component(guard_in, "Guardrails (Input)", "Presidio + custom", "PII, prompt injection, нормализация")
        Component(planner, "Planner", "LangGraph node", "Plan-and-Solve: декомпозиция, next_action")
        Component(reflector, "Reflector", "LangGraph node", "Оценка достаточности контекста, решение о повторе")
        Component(rbac_enforcer, "RBAC Enforcer", "Python + policy", "Роли из JWT → фильтры Qdrant/Neo4j на каждом шаге")
        Component(tools_iface, "Tools Interface", "LangGraph ToolNode", "Каталог инструментов, JSON schema, вызов Data Plane")
        Component(memory, "Memory Module", "LangGraph state + checkpointer", "Short-term: AgentState; Long-term: история сессий")
        Component(llm_client, "LLM Client", "vLLM client + streaming", "Вызов генерации, SSE-чанки")
        Component(guard_out, "Guardrails (Output)", "Presidio + citation check", "PII, проверка used_*_ids, утечки")
        Component(streamer, "Streaming Handler", "SSE / WebSocket", "Трансляция токенов во Frontend")
        Component(audit, "Audit Logger", "OTel + PG writer", "Запись audit_logs, span-атрибуты")
    }

    Rel(apigw, req_handler, "POST /chat (JWT)")
    Rel(req_handler, guard_in, "Проверка входа")
    Rel(req_handler, memory, "Инициализация state, thread_id")
    Rel(guard_in, planner, "Очищенный запрос")
    Rel(planner, rbac_enforcer, "Запрос фильтров")
    Rel(planner, tools_iface, "next_action=retrieve|tool")
    Rel(tools_iface, rbac_enforcer, "Запрос фильтров на каждый retrieval")
    Rel(rbac_enforcer, qdrant, "Vector search + acl_tags filter")
    Rel(rbac_enforcer, neo4j, "Cypher + acl_tags на каждом hop")
    Rel(tools_iface, embed, "Эмбеддинг запроса")
    Rel(tools_iface, rerank, "Rerank контекста")
    Rel(tools_iface, llm_client, "Контекст для генерации")
    Rel(llm_client, vllm, "Generate (streaming)")
    Rel(llm_client, reflector, "Черновик ответа")
    Rel(reflector, planner, "Цикл: повторный retrieve")
    Rel(reflector, guard_out, "Финальный ответ")
    Rel(guard_out, streamer, "Проверенный ответ")
    Rel(streamer, apigw, "SSE-чанки")
    Rel(req_handler, audit, "Событие запроса")
    Rel(guard_out, audit, "Событие ответа")
    Rel(audit, pg, "INSERT audit_logs")

    UpdateLayoutConfig($c4ShapeInRow="4", $c4BoundaryInRow="1")
```

> **Fallback:** если Mermaid C4Component не рендерится в вашей версии GitHub —
> замените на `flowchart LR` с подграфами `subgraph Orchestrator`. Скажите, дам
> готовый вариант.

---

### 5.2. Компоненты: ответственность и интерфейсы

| Компонент | Технология | Ответственность | Входы | Выходы | Связанный ADR |
|---|---|---|---|---|---|
| **Request Handler** | FastAPI endpoint | Приём `POST /chat`, извлечение и валидация JWT, инициализация `AgentState`, генерация `thread_id` (UUID), привязка к `user_id` | HTTP, JWT | `AgentState`, `thread_id` | ADR-004 §4 |
| **Guardrails (Input)** | Presidio + custom | PII-детекция (СНИЛС, ИНН, паспорт, карты), prompt injection (regex + классификатор), нормализация запроса | `query`, `roles` | `guardrails_input_ok`, очищенный `query` | ADR-003 §6 |
| **Planner** | LangGraph node | Plan-and-Solve: декомпозиция запроса, выбор `next_action` (`retrieve`/`tool`/`end`), инкремент `iteration` | `query`, `messages`, `iteration` | `plan[]`, `next_action` | ADR-004 §3.5 |
| **Reflector** | LangGraph node | Оценка достаточности `reranked_context`, решение о повторе retrieval или переходе к `guard_out` | `reranked_context`, `citations` | `next_action` (`retrieve`/`end`) | ADR-004 §3.5 |
| **RBAC Enforcer** | Python + policy | **Читает роли из проверенного JWT** (не из state), формирует фильтры для Qdrant (`acl_tags ⊆ roles`) и Neo4j (`all(x IN nodes(path))`), передаёт в Tools Interface | JWT, `roles` | Qdrant `Filter`, Cypher-параметры | ADR-003 §6, ADR-004 §6 |
| **Tools Interface** | LangGraph `ToolNode` | Каталог инструментов: `vector_search`, `graph_query`, `ocr_tool`, `calculator`. JSON schema для каждого, валидация аргументов, вызов Data Plane | `next_action`, `plan[]` | `vector_hits`, `graph_nodes`, `graph_edges` | ADR-002 §7 |
| **Memory Module** | LangGraph state + checkpointer | Short-term: `AgentState` (сообщения, контекст). Long-term: checkpointer (`SqliteSaver`/`PostgresSaver`), история сессий по `thread_id` | `thread_id`, `AgentState` | Состояние, история | ADR-004 §4 |
| **LLM Client** | vLLM client | Вызов `/v1/chat/completions` (streaming), сборка промпта с `reranked_context`, передача `roles` в метаданных для аудита | `reranked_context`, `query` | Стрим токенов, `citations` | ADR-005 §7 |
| **Guardrails (Output)** | Presidio + citation check | Проверка, что `used_chunk_ids`/`used_node_ids ⊆ разрешённое множество`, PII в ответе, отсутствие ссылок на `denied_ids` | Сырой ответ LLM | `guardrails_output_ok`, финальный ответ | ADR-003 §6 |
| **Streaming Handler** | SSE / WebSocket | Трансляция проверенных чанков во Frontend, буферизация последнего чанка до `guardrails_out` | Чанки от LLM | SSE-события | ADR-004 §5 |
| **Audit Logger** | OTel + PG writer | Запись `audit_logs` (`user_id`, `roles`, `retrieved_ids`, `denied_ids`, `latency_ms`), span-атрибуты | События от всех узлов | `INSERT audit_logs` | ADR-003 §6 |

---

### 5.3. Memory Module (детально)

Задание требует **Memory module** — разделяем на два уровня:

| Уровень | Что хранит | Где | Время жизни |
|---|---|---|---|
| **Short-term** | `AgentState`: `messages`, `plan`, `iteration`, `next_action`, `vector_hits`, `graph_nodes`, `reranked_context`, `citations` | В памяти процесса LangGraph | Один запрос (или сессия до `end`) |
| **Long-term** | Чекпоинты состояния по `thread_id`; история диалога | `SqliteSaver` (демо) / `PostgresSaver` (production) | До retention policy |

**Правила:**

- **`thread_id` = `session_id`**, генерируется как UUID в Request Handler,
  **привязан к `user_id`**. Перед `get_state(thread_id)` — проверка владельца
  (иначе cross-user доступ).
- **Сырой текст секретных чанков не хранится дольше, чем нужно.** После
  `generate` поле `reranked_context` очищается (или хранятся только `chunk_id`).
- **Шифрование чекпоинтов** через `EncryptedSerializer` (AES, ключ из Vault).
- **Retention policy:** старые чекпоинты периодически удаляются.
- **Checkpointer — не граница безопасности.** RBAC-фильтр применяется на
  каждом retrieval, даже если состояние загружено из чекпоинта (ADR-004 §6).

---

### 5.4. Planner (детально)

**Паттерн:** Plan-and-Solve + ReAct (гибрид).

| Шаг | Что делает Planner | Результат в state |
|---|---|---|
| 1 | Декомпозирует запрос на подзадачи (например, «найти оборудование → найти ответственного → проверить контракт») | `plan[]` |
| 2 | Выбирает `next_action`: `retrieve` (нужен поиск) / `tool` (вызов инструмента) / `end` (контекста достаточно) | `next_action` |
| 3 | Инкрементирует `iteration`, проверяет `max_iterations` (жёсткий предел, например 5) | `iteration` |
| 4 | При `next_action == "tool"` — формирует `tool_calls` с JSON-аргументами | `messages` (tool_calls) |

**Почему не чистый ReAct:** 7B-модель склонна к зацикливанию и «размышлениям
вслух». Plan-and-Solve даёт явный план и жёсткий предел итераций — это
митигация риска из ADR-004 §8.

**Промпт Planner:** отдельный system-prompt с инструкцией вернуть JSON
`{plan: [...], next_action: "..."}`. Валидация через Pydantic; при невалидном
JSON — retry с `temperature=0`, затем fallback на `next_action="retrieve"`.

---

### 5.5. Tools Interface (детально)

Каталог инструментов (каждый — с JSON schema для аргументов):

| Инструмент | Аргументы | Что вызывает | Возвращает |
|---|---|---|---|
| `vector_search` | `query`, `top_k`, `roles` | Qdrant (с RBAC pre-filter) | `vector_hits[]` |
| `graph_query` | `seed_entities[]`, `max_hops`, `roles` | Neo4j (Cypher с фильтром на каждом узле) | `graph_nodes[]`, `graph_edges[]` |
| `ocr_tool` | `file_id`, `page` | PaddleOCR (fallback) или VLM | `text` |
| `calculator` | `expression` | Локальный eval (без сети) | `number` |

**Правила:**

- **RBAC Enforcer вызывается перед каждым retrieval-инструментом.** Роли
  берутся из JWT, а не из `state.roles` (ADR-004 §6).
- **Валидация аргументов** через JSON schema; невалидные — отклоняются, в
  `messages` возвращается ошибка для LLM.
- **Таймауты и circuit breaker** на каждый инструмент (Qdrant/Neo4j/vLLM):
  при деградации — graceful degradation (например, `graph_query` недоступен →
  работаем только с `vector_hits`, в ответе помечаем «графовый контекст
  недоступен»).
- **Идемпотентность:** `vector_search` и `graph_query` — read-only, безопасны
  для retry. `ocr_tool` — кэшируется по `(file_id, page)`.

---

### 5.6. RBAC Enforcer (детально)

**Ключевой принцип:** RBAC Enforcer — **отдельный компонент**, а не строчка в
коде retrieval. Он вызывается на каждом шаге, где данные покидают Data Plane.

| Точка вызова | Что проверяет | Что формирует |
|---|---|---|
| `vector_search` | `roles` из JWT | Qdrant `Filter(must=[FieldCondition(key="acl_tags", match=MatchAny(any=roles))])` |
| `graph_query` | `roles` из JWT | Cypher-параметр `$user_roles`, условие `all(x IN nodes(path) WHERE any(r IN $user_roles WHERE r IN x.acl_tags))` |
| `guardrails_out` | `used_chunk_ids`, `used_node_ids` | Проверка `⊆ разрешённое множество`; иначе — блок |
| `audit` | `roles`, `retrieved_ids`, `denied_ids` | Запись в `audit_logs` |

**Почему роли из JWT, а не из state:** state может быть загружен из чекпоинта
(устаревшие роли) или подменён. JWT подписан и проверен API Gateway — это
единственный доверенный источник ролей в рамках запроса.

**Fail-closed:** если `roles` пуст или JWT невалиден — запрос отклоняется на
уровне Request Handler (401), до попадания в retrieval.

---

### 5.7. Guardrails (Input / Output)

| Компонент | Проверки | Действие при срабатывании |
|---|---|---|
| **Guardrails (Input)** | PII (Presidio + кастомные recognizers для СНИЛС/ИНН/паспорт/карт), prompt injection (regex + классификатор) | Блок запроса, `blocked: pii` / `blocked: prompt_injection` в аудите, ответ 400 |
| **Guardrails (Output)** | PII в ответе, citation check (`used_*_ids ⊆ разрешённое`), отсутствие `denied_ids` в цитатах | Блок/редактирование ответа, `blocked: output_guardrail` в аудите |

**Citation check** — ключевой для GraphRAG: каждый факт в ответе должен
ссылаться на `chunk_id`/`node_id`, который прошёл RBAC-фильтр. Если LLM
«галлюцинирует» ссылку на секретный chunk — guardrail вырезает её или
блокирует ответ целиком.

---

### 5.8. Поток внутри Агента (один запрос)

```
1. Request Handler: JWT → roles, thread_id, AgentState
2. Guardrails (Input): PII / prompt injection → guardrails_input_ok
3. Planner: plan[], next_action
4. [цикл] Tools Interface → RBAC Enforcer → Qdrant/Neo4j → vector_hits/graph_*
5. Reranker → reranked_context
6. LLM Client → vLLM (streaming) → черновик
7. Reflector: контекст достаточен? → да: guard_out; нет: повторный retrieve (до max_iterations)
8. Guardrails (Output): citation check, PII, used_*_ids
9. Streaming Handler: SSE-чанки → Frontend
10. Audit Logger: audit_logs (user_id, roles, retrieved_ids, denied_ids, latency_ms)
```

---

### 5.9. Обработка ошибок и деградация

| Ситуация | Поведение |
|---|---|
| Qdrant недоступен | Fallback на `graph_query` (если доступен); иначе — 503 с понятным сообщением |
| Neo4j недоступен | Fallback на `vector_search`; в ответе пометка «графовый контекст недоступен» |
| vLLM недоступен / таймаут | Retry с экспоненциальной задержкой (1–2 попытки); затем 503 |
| Reranker недоступен | Пропуск rerank, top-K из Qdrant напрямую (с пометкой в аудите) |
| Невалидный JSON от Planner | Retry `temperature=0`; fallback `next_action="retrieve"` |
| Превышен `max_iterations` | Принудительный `end`, ответ с пометкой «контекст неполный» |
| Guardrail заблокировал | Ответ 400/403 с причиной; запись в аудит |

---

### 5.10. Наблюдаемость на уровне компонентов

- **OTel span на каждый компонент:** `req_handler`, `guard_in`, `planner`,
  `tools_iface`, `rbac_enforcer`, `rerank`, `llm_client`, `reflector`,
  `guard_out`, `audit`.
- **Атрибуты span:** `iteration`, `next_action`, `roles`, `retrieved_count`,
  `denied_count`, `guardrail_blocked`.
- **Jaeger:** полный трейс запроса — видно, куда пошёл граф, сколько итераций,
  где сработал фильтр.
- **Prometheus:** `agent_iterations_total`, `agent_reflect_total`,
  `agent_tool_calls_total{tool}`, `agent_latency_p95`, `guardrail_blocks_total{reason}`.

---

## 6. Deployment Diagram

> **Примечание о нотации:** у Mermaid нет нативного `C4Deployment`, поэтому
> используется `flowchart` с `subgraph`, где `subgraph` = физический хост или
> сетевая зона. Это стандартная практика для Mermaid-деплой-диаграмм.

### 6.1. Диаграмма (demo-профиль, single-host + зоны)

```mermaid
flowchart TB
    subgraph EXT["🌐 Internet"]
        NOINT["❌ Air-gap<br/>нет исходящих соединений"]
    end

    subgraph CORP["🏢 Корпоративная сеть"]
        U1["Сотрудник<br/>браузер"]
        U2["Администратор<br/>браузер"]
        AD["Active Directory<br/>LDAPS :636"]
        FS["Файловые хранилища<br/>SMB/NFS/SFTP"]
    end

    subgraph HOST["🖥️ Demo-хост: Ubuntu 22.04 LTS<br/>CPU 8 cores · RAM 32 GB · NVMe 500 GB"]
        subgraph DMZ["DMZ · 172.20.10.0/24"]
            LB["Nginx<br/>TLS termination<br/>rate limit<br/>:443"]
            FE["Frontend<br/>Streamlit<br/>:8501"]
            GW["API Gateway<br/>FastAPI<br/>:8000"]
        end

        subgraph CTRL["Control Plane · 172.20.20.0/24"]
            AUTH["Auth Service<br/>:8001"]
            ORCH["Orchestrator<br/>LangGraph<br/>:8002"]
            GUARD["Guardrails<br/>Presidio<br/>:8003"]
            ING["Ingestion<br/>batch / cron"]
        end

        subgraph DATA["Data Plane · 172.20.30.0/24"]
            subgraph GPU["🎮 GPU-зона · RTX 4060 Ti 16GB"]
                VLLM["vLLM<br/>Qwen2.5-VL-7B-AWQ<br/>:8000<br/>VRAM ~12–13 GB"]
            end
            EMB["Embedding<br/>bge-m3<br/>:8004"]
            RER["Reranker<br/>bge-reranker-v2-m3<br/>:8005"]
            QD["Qdrant<br/>:6333 / :6334"]
            NEO["Neo4j Community<br/>:7687 / :7474"]
            PG["PostgreSQL<br/>:5432"]
        end

        subgraph OBS["Observability · 172.20.40.0/24"]
            OTEL["OTel Collector<br/>:4317"]
            JAEG["Jaeger<br/>:16686"]
            PROM["Prometheus<br/>:9090"]
            GRAF["Grafana<br/>:3000"]
        end

        subgraph SEC["Secrets · 172.20.50.0/24"]
            VAULT["HashiCorp Vault<br/>:8200<br/>dev / file backend"]
        end

        VOL["💾 Persistent Volumes<br/>/var/lib/secure-graphrag/"]
    end

    U1 -->|HTTPS| LB
    U2 -->|HTTPS| LB
    LB -->|"proxy"| FE
    LB -->|"proxy"| GW
    GW -->|"JWT"| AUTH
    GW -->|"POST /chat"| ORCH
    ORCH -->|"guardrails"| GUARD
    ORCH -->|"embed"| EMB
    ORCH -->|"vector search"| QD
    ORCH -->|"cypher"| NEO
    ORCH -->|"rerank"| RER
    ORCH -->|"generate"| VLLM
    ORCH -->|"audit/sessions"| PG
    ING -->|"NER/RE"| VLLM
    ING -->|"embed"| EMB
    ING -->|"upsert"| QD
    ING -->|"MERGE"| NEO
    ING -->|"meta"| PG
    AUTH -.->|"LDAPS"| AD
    ING -.->|"read docs"| FS
    GW -.->|"secrets"| VAULT
    ORCH -.->|"secrets"| VAULT
    AUTH -.->|"secrets"| VAULT
    GW -.->|"traces"| OTEL
    ORCH -.->|"traces"| OTEL
    OTEL -.-> JAEG
    OTEL -.-> PROM
    PROM -.-> GRAF
    QD -.-> VOL
    NEO -.-> VOL
    PG -.-> VOL
    NOINT -.-|"air-gap"| HOST

    style NOINT fill:#fee,stroke:#c00,color:#900
    style GPU fill:#e6f3ff,stroke:#1f6feb
    style HOST fill:#fafafa,stroke:#666
```

### 6.2. Хосты и ресурсы (demo-профиль)

| Хост | Роль | CPU | RAM | GPU | Диск | Зона |
|---|---|---|---|---|---|---|
| **demo-host** | Все контейнеры (Docker Compose) | 8 cores | 32 GB | **RTX 4060 Ti 16GB** | 500 GB NVMe | DMZ + Internal + Data + Obs + Secrets (через Docker networks) |
| **AD / LDAP** | Аутентификация | — | — | — | — | Корпоративная сеть |
| **Файловые хранилища** | Источник документов | — | — | — | — | Корпоративная сеть |

> На demo-профиле все контейнеры живут на одном хосте, но **логически
> разделены Docker-сетями** с CIDR из §6.1. Это позволяет воспроизвести
> сегментацию сети на одном железе и показать её на демо.

**Бюджет RAM (demo, ориентир):**

| Компонент | RAM (idle) | RAM (peak) |
|---|---|---|
| vLLM (Qwen2.5-VL-7B-AWQ) | ~8 GB | ~12 GB |
| Qdrant | ~500 MB | ~2 GB |
| Neo4j Community | ~1 GB | ~2 GB |
| PostgreSQL | ~200 MB | ~1 GB |
| Orchestrator + Guardrails + Auth | ~500 MB | ~1 GB |
| Embedding + Reranker (CPU) | ~1.5 GB | ~2 GB |
| Frontend + Nginx + Obs | ~1 GB | ~2 GB |
| **Итого** | **~13 GB** | **~22 GB** |

### 6.3. GPU-ресурсы

| Параметр | Значение |
|---|---|
| GPU | **NVIDIA RTX 4060 Ti 16GB** (Ada Lovelace) |
| Драйвер | NVIDIA Driver ≥ 550, CUDA ≥ 12.4 |
| Контейнер | `vllm/vllm-openai:latest` с `--gpus all` (или `--device nvidia.com/gpu=0`) |
| Модель | `Qwen2.5-VL-7B-Instruct-AWQ` |
| Квантизация | AWQ 4-bit (`--quantization awq --dtype float16`) |
| Пик VRAM | ~12–13 GB (веса + KV Cache + визуальный энкодер) |
| Запас | ~3–4 GB — конкурентность 1–2 запроса |
| Ограничения | `--max-model-len 16384`, `--limit-mm-per-prompt image=2`, лимит разрешения изображения |
| Fallback | `--cpu-offload-gb 4` при OOM на длинных контекстах |

**Правила эксплуатации GPU-зоны:**

- GPU **выделена только vLLM**. Embedding и Reranker на demo работают на CPU
  (чтобы не конкурировать за VRAM). В production — отдельные GPU-реплики.
- **Мониторинг:** `nvidia-smi` + `dcgm-exporter` → Prometheus (`GPU_MEM_USED`,
  `GPU_UTIL`, `GPU_TEMP`).
- **Конкурентность 1–2** — жёсткое ограничение демо (`--max-num-seqs 2`).
- **Очередь запросов:** API Gateway возвращает 429 при превышении; в production —
  горизонтальное масштабирование реплик vLLM.

### 6.4. Балансировка нагрузки

| Уровень | Механизм | Демо | Production |
|---|---|---|---|
| **L7 (вход)** | Nginx: TLS, rate limit, proxy к Frontend/API Gateway | ✅ 1 экземпляр | ✅ 2+ экземпляра (keepalived / VIP) |
| **API Gateway → Orchestrator** | Nginx upstream / K8s Service | 1 реплика | N реплик Orchestrator |
| **Orchestrator → vLLM** | OpenAI-совместимый endpoint; при N репликах — round-robin | 1 реплика | N реплик vLLM за Nginx/HAProxy |
| **Orchestrator → Qdrant/Neo4j/PG** | Клиентские пулы соединений; read-replica для PG | single-node | реплики / кластер |
| **Health checks** | `/healthz` на каждом сервисе; Nginx `max_fails`/`fail_timeout` | ✅ | ✅ |

**Ограничения демо:** Nginx — единственная точка входа; при его падении
платформа недоступна. Это осознанный компромисс MVP, зафиксирован в §6.9.

**Production-ориентир:** Nginx (2 экземпляра, VIP), K8s Service + Ingress,
HPA по CPU/GPU-утилизации для Orchestrator и vLLM.

### 6.5. Сетевая сегментация

| Зона | CIDR (demo) | Компоненты | Входящий трафик | Исходящий трафик |
|---|---|---|---|---|
| **Internet** | — | — | — | **❌ запрещён (air-gap)** |
| **Корпоративная сеть** | 10.0.0.0/8 | AD, файловые хранилища, пользователи | — | — |
| **DMZ** | 172.20.10.0/24 | Nginx, Frontend, API Gateway | HTTPS от пользователей | только в Internal / Data Plane |
| **Control Plane** | 172.20.20.0/24 | Auth, Orchestrator, Guardrails, Ingestion | только из DMZ | в Data Plane, AD, Vault |
| **Data Plane** | 172.20.30.0/24 | vLLM, Embedding, Reranker, Qdrant, Neo4j, PG | только из Control Plane | нет (кроме метрик в Obs) |
| **GPU-зона** | внутри Data Plane | vLLM | только из Control Plane | нет |
| **Observability** | 172.20.40.0/24 | OTel, Jaeger, Prometheus, Grafana | OTLP/метрики из всех зон | нет |
| **Secrets** | 172.20.50.0/24 | Vault | только из Control Plane / DMZ | нет |

**Правила файрвола (demo — Docker network isolation + iptables):**

- **DMZ → Internet:** DROP (air-gap).
- **DMZ → Data Plane:** DROP (только через Control Plane).
- **Data Plane → Internet:** DROP.
- **Data Plane → Control Plane:** DROP (инициация только от Control Plane).
- **Control Plane → Data Plane:** ALLOW на конкретные порты (Qdrant 6333/6334,
  Neo4j 7687, PG 5432, vLLM 8000, Embedding 8004, Reranker 8005).
- **Все → Observability:** ALLOW OTLP (4317/4318).
- **Control Plane / DMZ → Secrets:** ALLOW Vault 8200.

**Air-gap:** ни одна зона не имеет маршрута в интернет. Проверка на демо:
`curl https://example.com` из контейнера → timeout.

### 6.6. Управление секретами (Vault)

| Секрет | Где хранится | Кто читает | Ротация |
|---|---|---|---|
| JWT signing key | Vault KV (`secret/jwt`) | Auth Service, API Gateway | при компрометации |
| DB-пароли (PG, Neo4j, Qdrant) | Vault KV (`secret/db/*`) | Control Plane | при компрометации |
| LDAP bind password | Vault KV (`secret/ldap`) | Auth Service | по политике |
| Checkpointer encryption key | Vault KV (`secret/checkpoint`) | Orchestrator | при компрометации |
| TLS-сертификаты | Vault PKI (`pki/issue/demo`) | Nginx | автоматически (TTL) |
| API-ключи внутренних сервисов | Vault KV (`secret/internal/*`) | Control Plane | по политике |

**Способы доставки секретов:**

- **Demo:** Vault Agent sidecar / `vault-agent` в контейнере, рендер в
  in-memory файл или env (не в образ).
- **Production:** Vault Agent Injector (K8s) или CSI-драйвер; секреты
  монтируются в tmpfs, не попадают в логи.
- **Запрещено:** секреты в `docker-compose.yml`, в `.env` в репозитории, в
  переменных окружения образа.

**Vault dev-режим:** только для демо (in-memory, root token). В production —
Vault с file/Raft backend, auto-unseal, audit device.

### 6.7. Хранилище и persistent volumes

| Том | Что хранит | Размер (demo) | Backup |
|---|---|---|---|
| `qdrant-data` | Коллекции Qdrant | ~5–20 GB | snapshot в `/backup` |
| `neo4j-data` | Граф (nodes, edges, indexes) | ~1–5 GB | `neo4j-admin dump` |
| `pg-data` | `users`, `roles`, `audit_logs`, `sessions` | ~500 MB | `pg_dump` |
| `vllm-cache` | Веса модели, HF cache | ~7 GB (AWQ) | не бэкапится (перекачивается из локального зеркала) |
| `checkpoints` | Чекпоинты LangGraph (`SqliteSaver`) | ~100 MB | периодически |
| `vault-data` | Vault storage (demo — in-memory) | — | production: Raft snapshot |

**Правила:**

- Веса модели — **из локального зеркала** (air-gap), не из HuggingFace.
- Retention: `audit_logs` — 90 дней (demo), `checkpoints` — 7 дней.
- Backup — на локальный NAS / второй диск, без выхода в интернет.

### 6.8. Production-профиль (ориентир)

| Хост | Роль | GPU | RAM | Примечание |
|---|---|---|---|---|
| `gpu-node-1` | vLLM (Qwen2.5-VL-32B-AWQ) | 1× A100 80GB | 64 GB | реплика 1 |
| `gpu-node-2` | vLLM (Qwen2.5-VL-32B-AWQ) | 1× A100 80GB | 64 GB | реплика 2 |
| `ctrl-node-1..2` | API Gateway, Auth, Orchestrator, Guardrails | — | 32 GB | 2 реплики |
| `data-node-1` | Qdrant, Neo4j, PG | — | 64 GB | или отдельные хосты |
| `obs-node` | OTel, Jaeger, Prometheus, Grafana | — | 32 GB | — |
| `vault-node` | Vault (Raft) | — | 16 GB | — |
| `lb-node-1..2` | Nginx / HAProxy (VIP) | — | 8 GB | keepalived |

**Оркестрация:** Kubernetes (или Docker Swarm) + Helm-чарты в `/infra/helm/`.
**Масштабирование:** HPA по GPU-утилизации для vLLM; Nginx round-robin между
репликами.
**Секреты:** Vault Agent Injector, CSI-драйвер.

### 6.9. Отказоустойчивость и деградация (deployment-level)

| Отказ | Влияние | Поведение |
|---|---|---|
| **vLLM упал** | Нет генерации | API Gateway → 503; Orchestrator retry 1–2 раза; в production — переключение на реплику |
| **Qdrant упал** | Нет векторного поиска | Fallback на `graph_query`; в ответе пометка «векторный контекст недоступен» |
| **Neo4j упал** | Нет графового контекста | Fallback на `vector_search`; пометка «графовый контекст недоступен» |
| **PG упал** | Нет аудита/сессий | Запросы продолжаются (аудит буферизуется в OTel), но сессии не сохраняются |
| **Vault недоступен** | Нет секретов | Control Plane не стартует (fail-fast); уже запущенные сервисы работают с закэшированными секретами до TTL |
| **Nginx упал** | Платформа недоступна | Demo — единственная точка отказа; production — VIP + keepalived |
| **GPU OOM** | Генерация падает | `--cpu-offload-gb`; снижение `--max-num-seqs`; алерт в Grafana |

**Health checks:** `/healthz` на каждом сервисе; Nginx `max_fails=3`,
`fail_timeout=30s`; Prometheus `up == 0` → алерт.

---

## 7. Sequence Diagram

> **Примечание о нотации:** Mermaid `sequenceDiagram` поддерживает `alt/opt/loop`
> и `Note over`, но не поддерживает вложенные `alt` внутри `loop` в некоторых
> версиях рендера. Поэтому флоу разбит на три диаграммы: основной happy path,
> ReAct tool execution и альтернативные сценарии.

### 7.1. Основной флоу (сложный запрос, Plan-and-Solve + reflect loop)

```mermaid
sequenceDiagram
    autonumber
    actor U as Сотрудник
    participant FE as Frontend
    participant GW as API Gateway
    participant AUTH as Auth Service
    participant ORCH as Orchestrator (LangGraph)
    participant GIN as Guardrails (Input)
    participant PLAN as Planner
    participant RBAC as RBAC Enforcer
    participant EMB as Embedding
    participant QD as Qdrant
    participant NEO as Neo4j
    participant RER as Reranker
    participant VLLM as vLLM
    participant REF as Reflector
    participant GOUT as Guardrails (Output)
    participant PG as PostgreSQL
    participant OBS as OTel / Jaeger

    U->>FE: Вопрос (HTTPS)
    FE->>GW: POST /chat (SSE) + JWT
    GW->>AUTH: Валидация JWT
    AUTH-->>GW: roles[], user_id
    GW->>ORCH: AgentState {query, roles, thread_id}
    ORCH->>OBS: span: request.start

    ORCH->>GIN: Guardrails(Input)
    GIN->>GIN: PII + prompt injection
    GIN-->>ORCH: guardrails_input_ok = true

    ORCH->>PLAN: plan(query)
    PLAN->>VLLM: Plan-and-Solve (structured JSON)
    VLLM-->>PLAN: {plan[], next_action: "retrieve"}
    PLAN-->>ORCH: state.plan, state.next_action
    ORCH->>ORCH: iteration = 1

    loop Цикл retrieval (пока next_action == "retrieve" и iteration ≤ max_iterations)
        ORCH->>RBAC: roles (из JWT, не из state)
        RBAC-->>ORCH: Qdrant Filter(acl_tags ⊆ roles)

        ORCH->>EMB: embed(query)
        EMB-->>ORCH: q_emb

        ORCH->>QD: search(q_emb, filter, top_k=20)
        QD-->>ORCH: vector_hits (RBAC pre-filtered)

        ORCH->>RBAC: roles (из JWT)
        RBAC-->>ORCH: Cypher params
        ORCH->>NEO: graph_query(seed_entities, max_hops=2, roles)
        NEO-->>ORCH: graph_nodes, graph_edges (RBAC на каждом hop)

        ORCH->>RER: rerank(query, context, top_n=8)
        RER-->>ORCH: reranked_context

        ORCH->>VLLM: generate(prompt + reranked_context, stream=true)
        VLLM-->>ORCH: stream-чанки токенов

        ORCH->>REF: контекст достаточен?
        alt Контекст достаточен
            REF-->>ORCH: next_action = "end"
        else Нужен ещё retrieval
            REF-->>ORCH: next_action = "retrieve"
            ORCH->>ORCH: iteration++
        end
    end

    ORCH->>GOUT: Guardrails(Output)
    GOUT->>GOUT: PII + citation check (used_*_ids ⊆ allowed)
    GOUT-->>ORCH: guardrails_output_ok = true

    ORCH-->>FE: SSE: финальный чанк + citations
    FE-->>U: Ответ + ссылки на источники

    ORCH->>PG: INSERT audit_logs (user_id, roles, retrieved_ids, denied_ids, latency_ms)
    ORCH->>OBS: span: request.end
```

**Что видно на диаграмме:**

- **JWT → roles** извлекаются на API Gateway; Orchestrator получает `roles` в
  `AgentState`, но **RBAC Enforcer на каждом шаге берёт роли из JWT** (показано
  двумя вызовами `RBAC` с пометкой «из JWT, не из state» — ADR-004 §6).
- **Двойной pre-filter**: Qdrant (`acl_tags ⊆ roles`) **и** Neo4j (фильтр на
  каждом узле пути).
- **Rerank** идёт после retrieval, до генерации.
- **Reflect loop** — условный переход `generate → reflect → retrieve` (или
  `end`), с жёстким `max_iterations`.
- **Output guardrail** — до отправки финального чанка пользователю.

---

### 7.2. ReAct Tool Execution (ветка `tool_call`)

Когда Planner решает, что нужен инструмент (например, `ocr_tool` для скана или
`calculator` для численного вопроса), граф уходит в ветку ReAct:

```mermaid
sequenceDiagram
    autonumber
    participant ORCH as Orchestrator (LangGraph)
    participant PLAN as Planner
    participant VLLM as vLLM
    participant TOOLS as Tools Interface
    participant RBAC as RBAC Enforcer
    participant OCR as PaddleOCR / VLM
    participant CALC as Calculator
    participant GOUT as Guardrails (Output)

    ORCH->>PLAN: next_action = "tool"
    PLAN->>VLLM: Сформировать tool_calls (JSON schema)
    VLLM-->>PLAN: {tool: "ocr_tool", args: {file_id, page}}
    PLAN-->>ORCH: messages += tool_calls

    ORCH->>TOOLS: execute(tool_call)
    TOOLS->>TOOLS: Валидация аргументов по JSON schema

    alt tool == "ocr_tool"
        TOOLS->>RBAC: roles (из JWT) → проверка доступа к file_id
        RBAC-->>TOOLS: allowed / denied
        TOOLS->>OCR: extract(file_id, page)
        OCR-->>TOOLS: text
        TOOLS-->>ORCH: messages += tool_result

    else tool == "calculator"
        TOOLS->>CALC: eval(expression)
        CALC-->>TOOLS: number
        TOOLS-->>ORCH: messages += tool_result

    else tool == "graph_query"
        TOOLS->>RBAC: roles (из JWT)
        RBAC-->>TOOLS: Cypher params
        TOOLS->>RBAC: (Neo4j)
        RBAC-->>TOOLS: graph_nodes, graph_edges
        TOOLS-->>ORCH: messages += tool_result
    end

    ORCH->>VLLM: generate(messages + tool_result)
    VLLM-->>ORCH: финальный ответ

    ORCH->>GOUT: Guardrails(Output)
    GOUT-->>ORCH: ok
```

**Что видно:**

- **Tool Execution** — отдельный шаг с валидацией аргументов по JSON schema.
- **RBAC Enforcer** вызывается **перед** инструментом, который обращается к
  данным (`ocr_tool`, `graph_query`), а не после.
- **ReAct-цикл**: `tool_result` возвращается в `messages`, LLM продолжает
  генерацию. Цикл ограничен `max_iterations`.
- **Tool Execution** не является «чёрным ящиком» — каждый вызов виден в трейсе
  Jaeger как отдельный span.

---

### 7.3. Альтернативные сценарии (alt/error)

```mermaid
sequenceDiagram
    autonumber
    actor U as Сотрудник
    participant GW as API Gateway
    participant GIN as Guardrails (Input)
    participant ORCH as Orchestrator
    participant RBAC as RBAC Enforcer
    participant QD as Qdrant
    participant VLLM as vLLM
    participant GOUT as Guardrails (Output)
    participant PG as PostgreSQL

    U->>GW: Запрос + JWT
    GW->>GIN: Guardrails(Input)

    alt Prompt injection / PII во входе
        GIN-->>GW: blocked: prompt_injection / pii
        GW-->>U: 400 Bad Request
        GW->>PG: audit: blocked
    else Вход чист
        GIN-->>ORCH: ok
        ORCH->>RBAC: roles (JWT)
        RBAC->>QD: search(filter)
        alt Все чанки отсечены RBAC (denied_ids == top_k)
            QD-->>ORCH: []
            ORCH->>ORCH: reflect → retry (или end при max_iterations)
            ORCH-->>U: «Недостаточно доступных данных для ответа»
        else Есть разрешённый контекст
            QD-->>ORCH: vector_hits
            ORCH->>VLLM: generate(...)

            alt vLLM timeout / недоступен
                VLLM-->>ORCH: timeout
                ORCH-->>GW: 503 Service Unavailable
                GW-->>U: 503
            else Генерация успешна
                VLLM-->>ORCH: draft
                ORCH->>GOUT: Guardrails(Output)
                alt Citation check failed / PII в ответе
                    GOUT-->>ORCH: blocked: output_guardrail
                    ORCH-->>U: «Ответ заблокирован политикой безопасности»
                else Output ok
                    GOUT-->>ORCH: ok
                    ORCH-->>U: Streaming response
                end
            end
        end
    end

    ORCH->>PG: INSERT audit_logs (все ветки)
```

**Что видно:**

- **Guardrails (Input)** блокирует запрос до попадания в retrieval.
- **RBAC deny** — если все чанки отсече# §7 Sequence Diagram

Правильная нумерация после добавления Deployment (§6): Sequence встаёт как **§7**, «Сетевые зоны» становятся **§8**, «Разделы в наполнении» — **§9**, «Ссылки» — **§10**.

Ниже — готовый раздел для `docs/ADD.md`. Он закрывает требование «Детальный флоу обработки сложного запроса (User → Guardrails → Rerank → Agent Loop → Tool Execution → Response)» и показывает оба паттерна из ADR-004: **Plan-and-Solve** (цикл retrieval) и **ReAct** (tool execution).

```markdownны, Orchestrator уходит в `reflect` →
  retry или `end`. Пользователь получает понятное сообщение, а не пустой ответ.
- **vLLM timeout** → 503, не «зависший» запрос.
- **Guardrails (Output)** блокирует ответ при citation check failure.
- **Audit** пишется во всех ветках, включая блокировки.

---

### 7.4. Тайминги и SLA-ориентиры

> **Статус:** ориентиры для demo-профиля (RTX 4060 Ti 16GB, Qwen2.5-VL-7B-AWQ,
> конкурентность 1–2). Будут уточнены после нагрузочных замеров (Load Test
> Report). Не являются гарантией.

| Шаг | Ориентир (p95) | Комментарий |
|---|---|---|
| Guardrails (Input) | < 50 ms | Presidio + regex |
| Embedding запроса | < 100 ms | bge-m3 на CPU |
| Qdrant search (top_k=20, filter) | < 50 ms | payload-фильтр pre-filter |
| Neo4j 2-hop (с фильтром на каждом узле) | < 150 ms | зависит от размера графа |
| Rerank (top_n=8) | < 300 ms | cross-encoder на CPU |
| TTFT (первый токен vLLM) | 2–5 s | 7B AWQ, длинный контекст |
| Генерация (полный ответ) | 3–10 s | зависит от длины ответа |
| Guardrails (Output) | < 50 ms | citation check + PII |
| **Итого (p95, один запрос)** | **8–15 s** | без учёта повторных итераций |
| Повторная итерация (reflect) | +3–8 s | если контекст неполный |

**Что важно для Load Test Report:**

- Зафиксировать **реальные** TTFT и tokens/s на 4060 Ti.
- Показать **p95** latency при конкурентности 1 и 2.
- Показать **max RPS** до деградации.
- Отдельно — latency **с rerank** и **без rerank** (влияние cross-encoder).

---

### 7.5. Соответствие требованиям задания

| Требование задания | Где на диаграмме |
|---|---|
| **User → Guardrails** | §7.1, шаги 6–8: `Guardrails (Input)` до Planner |
| **Rerank** | §7.1, шаги внутри `loop`: `Reranker` после retrieval |
| **Agent Loop** | §7.1, `loop` + `alt` в Reflector; §7.2, ReAct-цикл |
| **Tool Execution** | §7.2: `Tools Interface` + `RBAC Enforcer` + инструменты |
| **Response** | §7.1, шаги 30–32: `Guardrails (Output)` → SSE → User |
| **RBAC до retrieval** | §7.1: `RBAC` вызывается до `Qdrant` и `Neo4j`; роли из JWT |
| **Streaming** | §7.1: `VLLM` → `stream-чанки` → `SSE` → `User` |
| **Аудит** | §7.1, §7.3: `INSERT audit_logs` во всех ветках |
| **Деградация** | §7.3: `vLLM timeout → 503`, `RBAC deny → reflect/end` |

---

## 8. ER Diagram

> **Примечание о нотации:** классическая ER-диаграмма описывает одну
> реляционную БД. Наша модель **распределена по трём хранилищам**
> (PostgreSQL, Qdrant, Neo4j). Поэтому раздел разбит на:
> - **§8.1** — реляционное ядро (PostgreSQL), Mermaid `erDiagram`;
> - **§8.2** — схема Qdrant (векторы и payload);
> - **§8.3** — схема Neo4j (узлы и связи);
> - **§8.4** — таблицы checkpointer (управляются LangGraph);
> - **§8.5** — карта ссылок между хранилищами (какой ID что связывает);
> - **§8.6** — правила консистентности и retention.

### 8.1. Реляционное ядро (PostgreSQL)

```mermaid
erDiagram
    USERS ||--o{ USER_ROLES : "has"
    ROLES ||--o{ USER_ROLES : "assigned_to"
    ROLES ||--o{ PERMISSIONS : "grants"
    USERS ||--o{ SESSIONS : "owns"
    USERS ||--o{ AUDIT_LOGS : "performs"
    SESSIONS ||--o{ AUDIT_LOGS : "generates"
    AUDIT_LOGS ||--o{ AUDIT_EVENTS : "records"
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : "contains"
    DOCUMENTS ||--o{ INGESTION_JOBS : "processed_by"
    INGESTION_JOBS ||--o{ DOCUMENT_CHUNKS : "produces"

    USERS {
        uuid user_id PK
        text username UK
        text password_hash "bcrypt / argon2"
        text department
        boolean is_active
        timestamptz created_at
    }

    ROLES {
        uuid role_id PK
        text name UK "employee|finance|hr|admin|viewer"
        text description
    }

    USER_ROLES {
        uuid user_id FK
        uuid role_id FK
        timestamptz granted_at
    }

    PERMISSIONS {
        uuid permission_id PK
        text resource_type "document|chunk|entity|concept"
        text resource_id "doc_id|chunk_id|entity_id|concept_id"
        uuid role_id FK
        text acl_tag
    }

    DOCUMENTS {
        uuid doc_id PK
        text title
        text source_path "SMB/NFS/SFTP/ERP/CRM"
        text classification "public|internal|confidential|secret"
        text owner_dept
        text_array acl_tags "источник прав для Qdrant/Neo4j"
        bigint checksum_sha256
        int page_count
        text ingestion_status "pending|processing|done|failed"
        timestamptz created_at
        timestamptz updated_at
    }

    DOCUMENT_CHUNKS {
        uuid chunk_id PK
        uuid doc_id FK
        int page
        int chunk_index
        text text_preview "обрезанный текст для аудита"
        vector embedding_id "ссылка на Qdrant point id"
        text_array acl_tags "дублируется из DOCUMENTS"
        int token_count
    }

    INGESTION_JOBS {
        uuid job_id PK
        uuid doc_id FK
        text status "pending|running|done|failed"
        text phase "parse|chunk|embed|ner|graph"
        int chunks_created
        int entities_extracted
        int relations_extracted
        text error_message
        timestamptz started_at
        timestamptz finished_at
    }

    SESSIONS {
        uuid thread_id PK "= session_id (LangGraph)"
        uuid user_id FK
        text title
        timestamptz created_at
        timestamptz updated_at
        int message_count
        boolean is_archived
    }

    AUDIT_LOGS {
        bigint log_id PK
        uuid user_id FK
        uuid thread_id FK
        text query
        text_array roles "роли на момент запроса"
        text decision "allowed|blocked"
        text blocked_reason "pii|prompt_injection|output_guardrail"
        int iteration_count
        int latency_ms
        timestamptz created_at
    }

    AUDIT_EVENTS {
        bigint event_id PK
        bigint log_id FK
        text resource_type "chunk|node|edge"
        text resource_id "chunk_id|node_id"
        text access "allowed|denied"
        text source_store "qdrant|neo4j"
    }
```

**Уточнение к ADR-003 §4.1:** в ADR-003 `retrieved_ids` / `denied_ids` были
массивами в `audit_logs`. Здесь они **нормализованы в `audit_events`** — это
позволяет отвечать на вопросы вида «кто обращался к документу X» и «сколько
раз секретный chunk был отсечён» без сканирования массивов. ADR-003 обновляется
ссылкой на это уточнение (обратная совместимость: `AUDIT_EVENTS` — детализация
`AUDIT_LOGS`).

**Ключевые ограничения и индексы:**

| Таблица | Ограничение / индекс | Зачем |
|---|---|---|
| `users` | `UNIQUE(username)` | Логин |
| `user_roles` | `PRIMARY KEY(user_id, role_id)` | Без дублей |
| `permissions` | `UNIQUE(resource_type, resource_id, role_id, acl_tag)` | Идемпотентность |
| `documents` | `INDEX(ingestion_status)`, `INDEX(owner_dept)`, `GIN(acl_tags)` | Фильтры ingestion и админ-поиск |
| `document_chunks` | `UNIQUE(doc_id, chunk_index)`, `INDEX(doc_id)` | Связь с документом |
| `sessions` | `INDEX(user_id)`, `INDEX(updated_at DESC)` | История сессий |
| `audit_logs` | `INDEX(user_id, created_at DESC)`, `INDEX(created_at DESC)`, `GIN(roles)` | Аудит-запросы |
| `audit_events` | `INDEX(log_id)`, `INDEX(resource_type, resource_id)`, `INDEX(access)` | «Кто обращался к X» |

**Важно про `acl_tags`:** `DOCUMENTS.acl_tags` — **источник истины** для прав.
`DOCUMENT_CHUNKS.acl_tags` — денормализованная копия (для быстрых проверок).
Значения `acl_tags` совпадают с `ROLES.name` (соглашение: тег = имя роли).

---

### 8.2. Схема Qdrant (векторы и payload)

Коллекция **`chunks`** — одна на все документы (фильтрация по `acl_tags` и
`doc_id` через payload).

| Поле | Тип | Описание |
|---|---|---|
| **point id** | UUID | = `chunk_id` (совпадает с `DOCUMENT_CHUNKS.chunk_id`) |
| **vector** | float32[1024] | Эмбеддинг `bge-m3` (dense), distance = Cosine |
| **payload.doc_id** | UUID | Ссылка на `DOCUMENTS.doc_id` |
| **payload.page** | int | Страница |
| **payload.chunk_index** | int | Порядковый номер чанка |
| **payload.text** | string | Текст чанка (для передачи в LLM) |
| **payload.acl_tags** | string[] | Копия `DOCUMENTS.acl_tags` — фильтр RBAC |
| **payload.classification** | string | `public\|internal\|confidential\|secret` |
| **payload.owner_dept** | string | Отдел-владелец |
| **payload.created_at** | int (epoch) | Для retention / сортировки |
| **payload.source** | string | `SMB\|NFS\|SFTP\|ERP\|CRM` |

**Параметры коллекции:**

```json
{
  "vectors": {
    "size": 1024,
    "distance": "Cosine"
  },
  "hnsw_config": {
    "m": 16,
    "ef_construct": 100
  },
  "optimizers_config": {
    "indexing_threshold": 20000
  }
}
```

**Индексы payload (для быстрых pre-filter):**

```json
{
  "acl_tags": {"type": "keyword"},
  "doc_id": {"type": "keyword"},
  "classification": {"type": "keyword"},
  "owner_dept": {"type": "keyword"}
}
```

**Семантика фильтра RBAC:** `acl_tags ⊆ user_roles` реализуется как
`MatchAny(any=user_roles)` (пересечение ≠ ∅) — см. ADR-003 §6.

**Почему `text` хранится в payload, а не только в Neo4j:** для передачи чанка в
LLM после retrieval не нужно делать второй запрос в Neo4j — Qdrant отдаёт
контекст целиком. Neo4j `Chunk.text` дублирует для обхода графа без Qdrant.

---

### 8.3. Схема Neo4j (узлы и связи)

> Детальная онтология — в ADR-002 §5. Здесь — в формате модели данных.

**Метки (labels):**

| Label | Ключ | Свойства | Источник |
|---|---|---|---|
| `Document` | `doc_id` | `title`, `classification`, `owner_dept`, `acl_tags[]`, `page_count` | `DOCUMENTS` |
| `Chunk` | `chunk_id` | `doc_id`, `page`, `text`, `acl_tags[]` | `DOCUMENT_CHUNKS` + Qdrant |
| `Entity` | `entity_id` | `name`, `type` (`PERSON\|ORG\|EQUIPMENT\|LOCATION`), `aliases[]`, `acl_tags[]` | VLM NER/RE |
| `Concept` | `concept_id` | `name`, `acl_tags[]` | VLM / агрегация |
| `Role` | `name` | `description` | `ROLES` (синхронизация) |

**Типы связей:**

| Тип | От → К | Свойства | Назначение |
|---|---|---|---|
| `PART_OF` | `Chunk → Document` | — | Иерархия |
| `MENTIONS` | `Chunk → Entity` | `confidence` | Сущность упомянута в чанке |
| `RELATED_TO` | `Entity → Entity` | `type`, `confidence`, `source_chunk_id` | Связь сущностей |
| `ABOUT` | `Document → Concept` | `confidence` | Тема документа |
| `CAN_ACCESS` | `Role → Document\|Chunk\|Entity` | — | RBAC (дубль к `acl_tags`) |

**Ограничения (constraints):**

```cypher
CREATE CONSTRAINT doc_id_unique IF NOT EXISTS
FOR (d:Document) REQUIRE d.doc_id IS UNIQUE;

CREATE CONSTRAINT chunk_id_unique IF NOT EXISTS
FOR (c:Chunk) REQUIRE c.chunk_id IS UNIQUE;

CREATE CONSTRAINT entity_id_unique IF NOT EXISTS
FOR (e:Entity) REQUIRE e.entity_id IS UNIQUE;

CREATE CONSTRAINT concept_id_unique IF NOT EXISTS
FOR (k:Concept) REQUIRE k.concept_id IS UNIQUE;

CREATE CONSTRAINT role_name_unique IF NOT EXISTS
FOR (r:Role) REQUIRE r.name IS UNIQUE;
```

**Индексы:**

```cypher
CREATE INDEX entity_name_idx IF NOT EXISTS FOR (e:Entity) ON (e.name);
CREATE INDEX entity_type_idx IF NOT EXISTS FOR (e:Entity) ON (e.type);
CREATE INDEX document_acl_idx IF NOT EXISTS FOR (d:Document) ON (d.acl_tags);
CREATE INDEX chunk_acl_idx IF NOT EXISTS FOR (c:Chunk) ON (c.acl_tags);
CREATE INDEX entity_acl_idx IF NOT EXISTS FOR (e:Entity) ON (e.acl_tags);
```

**Правило RBAC:** `acl_tags` есть на **каждом** контентном узле (`Document`,
`Chunk`, `Entity`, `Concept`). Фильтр на каждом hop пути — см. ADR-003 §6.

---

### 8.4. Таблицы checkpointer (управляются LangGraph)

LangGraph `PostgresSaver` создаёт свои таблицы — **не наша схема**, но они
часть модели данных. Перечислены для полноты:

| Таблица | Что хранит |
|---|---|
| `checkpoints` | Метаданные чекпоинта: `thread_id`, `checkpoint_ns`, `checkpoint_id`, `parent_checkpoint_id`, `type`, `checkpoint` (JSONB) |
| `checkpoint_blobs` | Бинарные/большие поля состояния (сериализованный `AgentState`) |
| `checkpoint_writes` | Промежуточные записи (interrupt, pending writes) |

**Что попадает в чекпоинт из `AgentState`:** `messages`, `plan`, `iteration`,
`next_action`, `vector_hits` (только `chunk_id` после очистки — см. ADR-004
§4.3), `citations`, `used_chunk_ids`, `used_node_ids`.

**Правила:**

- **Шифрование:** `EncryptedSerializer` (AES, ключ из Vault) — состояние может
  содержать текст секретных чанков.
- **Retention:** старые чекпоинты чистятся по TTL (7 дней в demo).
- **`thread_id` = `sessions.thread_id`** — связь 1:1.
- **`sessions` в PostgreSQL — наш «фасад»** над чекпоинтами: список сессий
  пользователя для UI. Сами чекпоинты — в таблицах LangGraph.

---

### 8.5. Карта ссылок между хранилищами

| Ключ | PostgreSQL | Qdrant | Neo4j |
|---|---|---|---|
| **`doc_id`** | `DOCUMENTS.doc_id` (PK) | `payload.doc_id` | `Document.doc_id` (UK) |
| **`chunk_id`** | `DOCUMENT_CHUNKS.chunk_id` (PK) | point id | `Chunk.chunk_id` (UK) |
| **`entity_id`** | — (только аудит через `audit_events.resource_id`) | — | `Entity.entity_id` (UK) |
| **`concept_id`** | — | — | `Concept.concept_id` (UK) |
| **`role.name`** | `ROLES.name` | значения `payload.acl_tags` | `Role.name` + `CAN_ACCESS` |
| **`thread_id`** | `SESSIONS.thread_id` (PK) | — | — |
| **`user_id`** | `USERS.user_id` | — | — |

**Правило целостности (cross-store):**

- **`doc_id`** — мастер-ключ. Создаётся в PostgreSQL при ingestion; копируется
  в Qdrant payload и Neo4j `Document`.
- **`chunk_id`** — создаётся в PostgreSQL (`DOCUMENT_CHUNKS`), используется как
  point id в Qdrant и `Chunk.chunk_id` в Neo4j.
- **`acl_tags`** — мастер-значение в `DOCUMENTS.acl_tags`; копируется во все
  три хранилища при индексации (см. ADR-003 §5).
- **`role.name`** — синхронизируется из `ROLES` в Neo4j `Role` при старте
  (idempotent `MERGE`) и при изменении ролей.

---

### 8.6. Консистентность, retention, миграции

**Консистентность при ingestion:**

1. `DOCUMENTS` (status=`pending`) → `INGESTION_JOBS` (status=`running`).
2. Чанки → `DOCUMENT_CHUNKS` + Qdrant upsert (одна транзакция на документ, при
   сбое — компенсация: удалить чанки документа и повторить).
3. NER/RE → Neo4j `MERGE` (идемпотентно) + `DOCUMENTS.ingestion_status=done`.
4. Sanity-check: `COUNT(DOCUMENT_CHUNKS WHERE doc_id=X) == Qdrant.count(filter doc_id=X) == Neo4j.count(Chunk {doc_id=X})`.

**Retention:**

| Данные | TTL (demo) | TTL (production) | Механизм |
|---|---|---|---|
| `checkpoints` (LangGraph) | 7 дней | 30 дней | cron + `DELETE` |
| `audit_logs` | 90 дней | 1 год | cron + `DELETE` |
| `audit_events` | 90 дней | 1 год | каскад с `audit_logs` |
| Qdrant чанки | живут с документом | живут с документом | при удалении `DOCUMENTS` |
| Neo4j сущности | живут с документом | живут с документом | orphan-cleanup по `source_chunk_id` |

**Миграции:**

- PostgreSQL — Alembic (`backend/ingestion/migrations/`).
- Neo4j — Cypher-скрипты в `backend/ingestion/migrations/neo4j/` (idempotent).
- Qdrant — версионирование коллекции (`chunks_v1`, `chunks_v2`) при смене
  размерности эмбеддингов.
- LangGraph checkpointer — миграции библиотеки, не наши.

**Удаление документа:**

```
DELETE FROM documents WHERE doc_id=X
  → каскад: document_chunks, ingestion_jobs, permissions
  → Qdrant: delete points by payload doc_id=X
  → Neo4j: MATCH (d:Document {doc_id:X}) DETACH DELETE d;
           MATCH (c:Chunk {doc_id:X}) DETACH DELETE c;
           orphan-cleanup Entity без входящих MENTIONS
```

**Бэкап:**

- PostgreSQL — `pg_dump` (ежедневно).
- Neo4j — `neo4j-admin database dump` (ежедневно).
- Qdrant — snapshot API (ежедневно).
- Vault — Raft snapshot (production).
- Бэкапы — на локальный NAS, без выхода в интернет.

---

## 9. Data Flow

> **Назначение раздела:** показать, как данные перемещаются между
> компонентами — от источника до ответа пользователю, — с указанием
> **trust boundaries**, **классификации данных** и **точек применения RBAC**.
> Это дополняет C4 L2 (контейнеры) и Deployment (хосты): здесь фокус на
> **потоке данных**, а не на инфраструктуре.

### 9.1. Обзор: два контура

| Контур | Режим | Триггер | Результат |
|---|---|---|---|
| **Ingestion** | Офлайн (batch / cron) | Новый документ в источнике | Чанки в Qdrant, сущности/связи в Neo4j, метаданные в PostgreSQL |
| **Query** | Онлайн (per-request) | Запрос пользователя | Streaming-ответ + citations + запись в `audit_logs` |

**Ключевой принцип:** данные **не пересекают trust boundary без RBAC-фильтра**.
На ingestion права **назначаются** (`acl_tags`), на query — **применяются**
(pre-filter в Qdrant и Neo4j до попадания в LLM).

---

### 9.2. Ingestion Data Flow (офлайн)

```mermaid
flowchart LR
    subgraph SRC["📁 Источники (корпоративная сеть)"]
        FS["Файловые хранилища<br/>SMB / NFS / SFTP"]
        ERP["ERP<br/>REST / OData"]
        CRM["CRM<br/>REST"]
    end

    subgraph ING["⚙️ Ingestion Service (Control Plane)"]
        SCAN["Scanner<br/>cron / очередь"]
        PARSE["Parser<br/>PyMuPDF · pdfplumber"]
        OCR["OCR / VLM<br/>Qwen2.5-VL (основной)<br/>PaddleOCR (fallback)"]
        CHUNK["Chunker<br/>512–1024 токена<br/>overlap 10–15%"]
        ACL["ACL Propagator<br/>acl_tags из метаданных<br/>+ наследование"]
        NER["NER / RE<br/>VLM structured output<br/>+ rule-based fallback"]
        VAL["Validator<br/>Pydantic · JSON schema"]
    end

    subgraph DP["💾 Data Plane"]
        PG[("PostgreSQL<br/>DOCUMENTS<br/>DOCUMENT_CHUNKS<br/>INGESTION_JOBS")]
        EMB["Embedding<br/>bge-m3"]
        QD[("Qdrant<br/>chunks + acl_tags")]
        NEO[("Neo4j<br/>Document · Chunk<br/>Entity · Concept<br/>CAN_ACCESS")]
    end

    FS --> SCAN
    ERP --> SCAN
    CRM --> SCAN

    SCAN -->|"1. метаданные<br/>doc_id, owner_dept, classification"| PG
    SCAN --> PARSE
    PARSE -->|"текстовые PDF"| CHUNK
    PARSE -->|"сканы / чертежи"| OCR
    OCR -->|"текст + layout"| CHUNK

    CHUNK -->|"2. chunk_id, text, page"| PG
    CHUNK --> ACL
    ACL -->|"3. acl_tags (наследование)"| PG
    ACL -->|"3. acl_tags"| QD
    ACL -->|"3. acl_tags"| NEO

    CHUNK --> EMB
    EMB -->|"4. vector[1024]"| QD

    CHUNK --> NER
    NER --> VAL
    VAL -->|"5. entities, relations"| NEO

    PG -.->|"6. sanity-check<br/>count chunks"| QD
    PG -.->|"6. sanity-check<br/>count chunks"| NEO

    style SRC fill:#f5f5f5,stroke:#999
    style ING fill:#e6f3ff,stroke:#1f6feb
    style DP fill:#f0fff0,stroke:#2da44e
```

**Шаги ingestion (с указанием trust boundary):**

| # | Шаг | Где | Trust boundary | Что происходит с правами |
|---|---|---|---|---|
| 1 | Чтение метаданных источника | Ingestion → источник | **Корпоративная сеть → Control Plane** | `acl_tags` берутся из метаданных источника (owner_dept, classification) или задаются администратором |
| 2 | Парсинг / OCR | Ingestion | внутри Control Plane | — |
| 3 | Чанкинг + ACL Propagator | Ingestion | внутри Control Plane | `acl_tags` **наследуются** на все чанки документа |
| 4 | Эмбеддинг → Qdrant | Ingestion → Data Plane | **Control Plane → Data Plane** | `acl_tags` пишутся в payload Qdrant |
| 5 | NER/RE → Neo4j | Ingestion → Data Plane | **Control Plane → Data Plane** | `acl_tags` пишутся на узлы; создаются рёбра `CAN_ACCESS` от `Role` |
| 6 | Sanity-check | Ingestion → PG/Qdrant/Neo4j | внутри Data Plane | Проверка: `COUNT(chunks) == Qdrant.count == Neo4j.count(Chunk)` |

**Важно:** на ingestion **нет LLM-генерации ответа** — VLM используется только
для OCR и NER/RE (structured output). Это снижает риск «галлюцинаций» в графе:
сущности валидируются по JSON schema + rule-based fallback.

---

### 9.3. Query Data Flow (онлайн)

```mermaid
flowchart TB
    U["👤 Сотрудник<br/>браузер"] -->|"HTTPS + JWT"| GW["API Gateway<br/>JWT-валидация<br/>rate limit"]

    GW -->|"POST /chat"| ORCH["Orchestrator<br/>(LangGraph)"]
    GW -->|"JWT → roles"| AUTH["Auth Service"]
    AUTH -.->|"LDAPS"| AD["Active Directory"]

    subgraph TRUST1["🔒 Trust boundary 1: вход"]
        GIN["Guardrails (Input)<br/>PII · prompt injection"]
    end

    ORCH --> GIN
    GIN -->|"ok"| PLAN["Planner<br/>Plan-and-Solve"]
    GIN -->|"blocked"| BLK1["400 Bad Request"]
    BLK1 --> AUD["Audit Logger"]

    subgraph TRUST2["🔒 Trust boundary 2: retrieval"]
        RBAC["RBAC Enforcer<br/>роли из JWT"]
        EMB["Embedding<br/>bge-m3"]
        QD[("Qdrant<br/>pre-filter acl_tags")]
        NEO[("Neo4j<br/>filter на каждом hop")]
    end

    PLAN --> RBAC
    RBAC -->|"Filter(acl_tags ⊆ roles)"| QD
    PLAN --> EMB
    EMB -->|"q_emb"| QD
    RBAC -->|"Cypher params"| NEO
    QD -->|"vector_hits"| MERGE["Merge<br/>vector + graph"]
    NEO -->|"graph_nodes / edges"| MERGE

    MERGE --> RER["Reranker<br/>bge-reranker-v2-m3"]
    RER -->|"top_n=8"| VLLM["vLLM<br/>Qwen2.5-VL-7B-AWQ"]
    VLLM -->|"stream-чанки"| REF["Reflector<br/>контекст достаточен?"]

    REF -->|"retry (≤ max_iterations)"| PLAN
    REF -->|"end"| GOUT["Guardrails (Output)<br/>citation check · PII"]

    subgraph TRUST3["🔒 Trust boundary 3: выход"]
        GOUT
    end

    GOUT -->|"ok"| STREAM["Streaming Handler<br/>SSE"]
    GOUT -->|"blocked"| BLK2["Ответ заблокирован"]
    STREAM --> U

    ORCH -.-> AUD
    GOUT -.-> AUD
    AUD --> PG[("PostgreSQL<br/>audit_logs<br/>audit_events")]
    ORCH -.->|"sessions"| PG

    style TRUST1 fill:#fff3cd,stroke:#b8860b
    style TRUST2 fill:#d1ecf1,stroke:#0c5460
    style TRUST3 fill:#f8d7da,stroke:#721c24
```

**Поток данных по шагам (с классификацией):**

| # | Шаг | Данные | Классификация | Куда попадает |
|---|---|---|---|---|
| 1 | Запрос пользователя | `query`, `JWT` | **PII возможно** (в query) | API Gateway → Guardrails (Input) |
| 2 | Guardrails (Input) | `query` | PII маскируется / блокируется | Orchestrator |
| 3 | Planner | `query`, `plan` | internal | `AgentState` (checkpointer) |
| 4 | Embedding | `q_emb` | — | Qdrant |
| 5 | Qdrant pre-filter | `vector_hits` | **секретные чанки отсечены** | Orchestrator (только разрешённые) |
| 6 | Neo4j pre-filter | `graph_nodes`, `edges` | **секретные узлы отсечены** | Orchestrator |
| 7 | Rerank | `reranked_context` | **секретные чанки не попадают** | vLLM |
| 8 | vLLM generate | `prompt` | только разрешённый контекст | Stream → Guardrails (Output) |
| 9 | Guardrails (Output) | `answer`, `citations` | PII, citation check | Streaming Handler → User |
| 10 | Audit | `audit_logs`, `audit_events` | **без текста секретных чанков** | PostgreSQL |

**Ключевые trust boundaries:**

| Boundary | Что пересекает | Контроль |
|---|---|---|
| **TB-1: вход** | User → Control Plane | JWT-валидация, Guardrails (Input), rate limit |
| **TB-2: retrieval** | Control Plane → Data Plane | RBAC Enforcer (роли из JWT), pre-filter в Qdrant и Neo4j |
| **TB-3: выход** | Control Plane → User | Guardrails (Output): citation check, PII, `used_*_ids ⊆ allowed` |

---

### 9.4. Классификация данных и где они хранятся

| Класс данных | Примеры | Где хранится | Кто видит | Шифрование |
|---|---|---|---|---|
| **Публичные** | `acl_tags: ["public"]` | Qdrant, Neo4j, PG | все аутентифицированные | at-rest (диск) |
| **Внутренние** | `acl_tags: ["employee"]` | Qdrant, Neo4j, PG | сотрудники | at-rest |
| **Конфиденциальные** | `acl_tags: ["finance"]` | Qdrant, Neo4j, PG | роль `finance` | at-rest + RBAC |
| **Секретные** | `acl_tags: ["hr"]`, `["secret_hr"]` | Qdrant, Neo4j, PG | роль `hr` / `admin` | at-rest + RBAC + шифрование чекпоинтов |
| **PII** | ФИО, СНИЛС, ИНН, паспорт, карты | **не хранится в открытом виде** в `audit_logs`; маскируется Guardrails | — | маскирование |
| **Секреты инфраструктуры** | JWT-ключи, DB-пароли | Vault | Control Plane | Vault |

**Правила:**

- **`audit_logs` не содержит текста секретных чанков** — только `resource_id`
  в `audit_events`. Это важно: аудит не должен становиться каналом утечки.
- **Чекпоинты LangGraph** могут содержать `reranked_context` — шифруются
  (`EncryptedSerializer`), `reranked_context` очищается после `generate`
  (ADR-004 §4.3).
- **PII в query** маскируется Guardrails (Input) до записи в `audit_logs`
  (или не пишется вовсе — в `audit_logs.query` хранится нормализованный запрос
  без PII).
- **Веса модели** — из локального зеркала (air-gap), не из HuggingFace.

---

### 9.5. Точки применения RBAC в Data Flow

| Точка | Что фильтруется | Механизм | Связанный ADR |
|---|---|---|---|
| **Qdrant pre-filter** | Чанки | `Filter(must=[FieldCondition(key="acl_tags", match=MatchAny(any=roles))])` | ADR-003 §6 |
| **Neo4j pre-filter** | Узлы и пути | `all(x IN nodes(path) WHERE any(r IN $user_roles WHERE r IN x.acl_tags))` | ADR-003 §6 |
| **Reranker** | Контекст | Работает только с уже отфильтрованным | ADR-003 §6 |
| **Guardrails (Output)** | Citations | `used_chunk_ids ⊆ allowed_chunk_ids` | ADR-003 §6 |
| **Audit** | `audit_events` | `access: allowed | denied`, `source_store: qdrant | neo4j` | ADR-003 §11 |

**Критическое правило:** RBAC применяется **до** попадания данных в LLM.
Неавторизованные чанки/узлы **не попадают в prompt** — это не «LLM не
расскажет», а «LLM физически не видит».

---

### 9.6. Retention и удаление (data lifecycle)

| Событие | Что происходит | Где |
|---|---|---|
| **Новый документ** | `DOCUMENTS` (pending) → ingestion → `done` | PG → Qdrant → Neo4j |
| **Обновление документа** | Переиндексация: удалить старые чанки/сущности, вставить новые | PG → Qdrant → Neo4j |
| **Изменение `acl_tags`** | Переиндексация затронутого документа (MVP) | PG → Qdrant → Neo4j |
| **Удаление документа** | Каскад: `DOCUMENTS` → `DOCUMENT_CHUNKS` → Qdrant points → Neo4j `Document`/`Chunk` + orphan-cleanup `Entity` | PG → Qdrant → Neo4j |
| **TTL чекпоинтов** | 7 дней (demo) / 30 дней (production) | LangGraph checkpointer |
| **TTL аудита** | 90 дней (demo) / 1 год (production) | PG `audit_logs`, `audit_events` |
| **Ротация секретов** | Vault → Control Plane (reload) | Vault |

**Правило fail-closed:** если документ удалён, но `acl_tags` остались в
кэше/чекпоинте — RBAC-фильтр всё равно не найдёт чанк в Qdrant/Neo4j
(данных нет). Ошибка удаления не открывает доступ.

---

### 9.7. Соответствие требованиям задания

| Требование | Где в Data Flow |
|---|---|
| **Мультимодальность** | §9.2: `OCR / VLM` (Qwen2.5-VL) для сканов/чертежей; PaddleOCR fallback |
| **GraphRAG** | §9.2: `NER / RE → Neo4j`; §9.3: `Qdrant + Neo4j → Merge` |
| **RBAC до retrieval** | §9.3: `RBAC Enforcer` → `Qdrant pre-filter` / `Neo4j pre-filter`; §9.5 |
| **Air-gap** | §9.2–9.3: нет стрелок в интернет; веса из локального зеркала |
| **Аудит** | §9.3: `Audit Logger` → `audit_logs` / `audit_events`; без текста секретных чанков |
| **Streaming** | §9.3: `vLLM → Reflector → Guardrails (Output) → Streaming Handler → User` |
| **Guardrails** | §9.3: `Guardrails (Input)` до Planner; `Guardrails (Output)` до Streaming |
| **Trust boundaries** | §9.3: TB-1 (вход), TB-2 (retrieval), TB-3 (выход) |
| **Data classification** | §9.4: таблица классов данных и где они хранятся |

---

## Обновление остальных разделов

**Шапка документа:**

```markdown
| **Статус** | **Accepted** (все разделы ADD готовы: L1–L3, Deployment, Sequence, ER, Data Flow) |
```

**§10 «Сетевые зоны и air-gap»** (бывший §9) — без изменений. Можно добавить
ссылку: «детали потоков данных — в §9».

**§11 «Разделы в наполнении»** (бывший §10) — теперь все разделы готовы:

```markdown
## 11. Разделы в наполнении

| Раздел | Статус |
|---|---|
| C4 Level 1 — Context | ✅ Готово (§3) |
| C4 Level 2 — Container | ✅ Готово (§4) |
| C4 Level 3 — Component (Агент) | ✅ Готово (§5) |
| Deployment Diagram | ✅ Готово (§6) |
| Sequence Diagram | ✅ Готово (§7) |
| ER Diagram | ✅ Готово (§8) |
| Data Flow | ✅ Готово (§9) |

**Что дальше:** наполнение `/backend` (агент, ingestion, guardrails, RBAC),
`/infra` (docker-compose, Vault, observability), замеры для Load Test Report
(см. чек-листы в ADR-001…ADR-005).
```

**§12 «Ссылки»** (бывший §11) — без изменений.

## Коммит

```bash
git add docs/ADD.md
git commit -m "docs(add): add Data Flow section (ingestion + query, trust boundaries, RBAC points)"
```

## На что обратить внимание

- **§9.3, три trust boundary (TB-1, TB-2, TB-3)** — это то, что отличает Data Flow от «просто стрелочек». Ревьюер видит, где именно данные пересекают границу доверия и какой контроль на каждой границе.
- **§9.4, «audit_logs не содержит текста секретных чанков»** — важный момент: аудит не должен становиться каналом утечки. Это часто упускают.
- **§9.5, таблица точек применения RBAC** — прямой mapping на ADR-003. Видно, что RBAC применяется в четырёх местах, а не в одном.
- **§9.7, таблица соответствия** — построчный mapping на критерии задания. После этого ADD можно переводить в `Accepted` и переходить к коду.
- **§11, «Что дальше»** — честно показывает, что документация готова, а реализация — следующий этап. Это правильный статус для курсового проекта.

---

## Итог по документации

После этого раздела ADD закрыт полностью:

| Раздел | Статус |
|---|---|
| §1 Назначение | ✅ |
| §2 Ограничения и принципы | ✅ |
| §3 C4 L1 — Context | ✅ |
| §4 C4 L2 — Container | ✅ |
| §5 C4 L3 — Component | ✅ |
| §6 Deployment | ✅ |
| §7 Sequence | ✅ |
| §8 ER | ✅ |
| §9 Data Flow | ✅ |
| §10 Сетевые зоны | ✅ |
| §11 Разделы в наполнении | ✅ (все готовы) |
| §12 Ссылки | ✅ |

Плюс пять ADR: 0001 (стек), 0002 (GraphRAG), 0003 (RBAC), 0004 (LangGraph), 0005 (модель). Это закрывает **40% веса за архитектуру** и все критерии «Не принято» по документации.

Следующий этап — **реализация**: `/infra` (docker-compose) → `/backend` (ingestion, агент, guardrails, RBAC) → тесты → замеры. С чего начинаем?




## 10. Сетевые зоны и air-gap

| Зона | Компоненты | Доступ |
|---|---|---|
| **DMZ** | Frontend, API Gateway | Только HTTPS от пользователей; исходящие — только в Internal |
| **Internal (Control Plane)** | Auth, Orchestrator, Guardrails, Ingestion | Доступ к Data Plane и AD/LDAP |
| **Data Plane** | vLLM, Embedding, Reranker, Qdrant, Neo4j, PG | Доступ только из Control Plane |
| **GPU-зона** | vLLM (RTX 4060 Ti 16GB) | Выделенный сегмент |
| **Observability** | OTel, Jaeger, Prometheus, Grafana | Приём из всех зон |
| **Интернет** | — | **Отсутствует** (air-gap) |

**Правила:**

- Нет исходящих соединений в интернет ни из одной зоны.
- Data Plane не доступен из DMZ напрямую — только через Control Plane.
- Секреты — только из Vault, не в env-файлах.
- Детальная Deployment-диаграмма (с GPU, балансировкой, Vault) — в разделе 6.

---

## 11. Разделы в наполнении

| Раздел | Статус |
|---|---|
| C4 Level 1 — Context | ✅ Готово (§3) |
| C4 Level 2 — Container | ✅ Готово (§4) |
| C4 Level 3 — Component (Агент) | ✅ Готово (§5) |
| Deployment Diagram | ✅ Готово (§6) |
| Sequence Diagram | ✅ Готово (§7) |
| ER Diagram | ✅ Готово (§8) |
| Data Flow | ✅ Готово (§9) |

**Что дальше:** наполнение `/backend` (агент, ingestion, guardrails, RBAC),
`/infra` (docker-compose, Vault, observability), замеры для Load Test Report
(см. чек-листы в ADR-001…ADR-005).

---

## 12. Ссылки

- [ADR-001: Стек](adr/0001-stack-selection.md)
- [ADR-002: GraphRAG](adr/0002-graphrag.md)
- [ADR-003: RBAC](adr/0003-rbac.md)
- [ADR-004: LangGraph](adr/0004-langgraph.md)
- [ADR-005: Модель](adr/0005-model.md)
- [Диаграммы](diagrams/)
