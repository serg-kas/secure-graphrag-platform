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

---

## 5. Сетевые зоны и air-gap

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

## 6. Разделы в наполнении

| Раздел | Статус | Что будет |
|---|---|---|
| C4 Level 3 — Component (Агент) | ⏳ Planned | Memory, Planner, Tools Interface, Guardrails, RBAC Enforcer |
| Deployment Diagram | ⏳ Planned | GPU-ресурсы, балансировка, сегментация сети, Vault |
| Sequence Diagram | ⏳ Planned | Сложный запрос: Guardrails → Rerank → Agent Loop → Tools → Response |
| ER Diagram | ⏳ Planned | Векторы, чанки, сессии, логи, RBAC |
| Data Flow | ⏳ Planned | От ingestion до ответа (отдельная диаграмма — критерий «Не принято») |

---

## 7. Ссылки

- [ADR-001: Стек](adr/0001-stack-selection.md)
- [ADR-002: GraphRAG](adr/0002-graphrag.md)
- [ADR-003: RBAC](adr/0003-rbac.md)
- [ADR-004: LangGraph](adr/0004-langgraph.md)
- [ADR-005: Модель](adr/0005-model.md)
- [Диаграммы](diagrams/)
