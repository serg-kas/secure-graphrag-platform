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

## 7. Сетевые зоны и air-gap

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

## 8. Разделы в наполнении

| Раздел | Статус | Что будет |
|---|---|---|
| C4 Level 3 — Component (Агент) | ✅ Готово | Memory, Planner, Tools Interface, Guardrails, RBAC Enforcer |
| Deployment Diagram | ✅ Готово | GPU-ресурсы, балансировка, сегментация сети, Vault |
| Sequence Diagram | ⏳ Planned | Сложный запрос: Guardrails → Rerank → Agent Loop → Tools → Response |
| ER Diagram | ⏳ Planned | Векторы, чанки, сессии, логи, RBAC |
| Data Flow | ⏳ Planned | От ingestion до ответа (отдельная диаграмма — критерий «Не принято») |


---

## 9. Ссылки

- [ADR-001: Стек](adr/0001-stack-selection.md)
- [ADR-002: GraphRAG](adr/0002-graphrag.md)
- [ADR-003: RBAC](adr/0003-rbac.md)
- [ADR-004: LangGraph](adr/0004-langgraph.md)
- [ADR-005: Модель](adr/0005-model.md)
- [Диаграммы](diagrams/)
