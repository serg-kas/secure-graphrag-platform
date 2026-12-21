# secure-graphrag-platform

> On-premise мультимодальная GraphRAG-платформа для анализа корпоративных знаний:
> RBAC-фильтрация на этапе retrieval, агентная оркестрация на LangGraph,
> защита от утечек PII и prompt injection. Работает полностью автономно
> (air-gapped), без обращения к внешним API.

## Содержание

- [Ключевые возможности](#ключевые-возможности)
- [Архитектура](#архитектура)
- [Технологический стек](#технологический-стек)
- [Аппаратные профили](#аппаратные-профили)
- [Структура репозитория](#структура-репозитория)
- [Быстрый старт](#быстрый-старт)
- [Документация](#документация)
- [Лицензия](#лицензия)

## Ключевые возможности

| Требование | Реализация |
|---|---|
| **GraphRAG** | Qdrant (векторы) + Neo4j (граф сущностей и связей), гибридный retrieval + rerank |
| **Мультимодальность** | Qwen2.5-VL-7B-Instruct-AWQ: сканы, чертежи, сложные PDF, таблицы |
| **RBAC** | `acl_tags` в payload Qdrant + рёбра `CAN_ACCESS` в Neo4j; фильтрация **до** retrieval |
| **Агентная оркестрация** | LangGraph: stateful, ReAct / Plan-and-Solve, условные переходы и циклы |
| **Security-by-Design** | Input/Output Guardrails (PII, prompt injection), аудит, air-gap |
| **Observability** | OpenTelemetry → Jaeger, Prometheus/Grafana (tokens/sec, latency) |
| **On-premise** | Всё локально: vLLM, Qdrant, Neo4j, Vault; исходящие соединения отсутствуют |

## Архитектура

Полная архитектурная документация — в [`docs/ADD.md`](docs/ADD.md).

- C4 Level 1 (Context), Level 2 (Container), Level 3 (Component)
- Deployment Diagram (сегментация сети, GPU, Vault)
- Sequence Diagram (сложный запрос: Guardrails → Rerank → Agent Loop → Tools → Response)
- ER Diagram (векторы, чанки, сессии, логи, RBAC)
- Data Flow

Диаграммы — в [`docs/diagrams/`](docs/diagrams/).

## Технологический стек

| Слой | Компонент | Обоснование |
|---|---|---|
| LLM Serving | vLLM + AWQ | PagedAttention, continuous batching, нативная поддержка VLM |
| Модель | Qwen2.5-VL-7B-Instruct-AWQ | Мультимодальность, русский OCR, помещается в 16 ГБ VRAM |
| Embeddings | intfloat/multilingual-e5-large (или bge-m3) | Русский язык, on-prem |
| Vector DB | Qdrant | Payload-фильтры для RBAC |
| Graph DB | Neo4j Community | Cypher, визуализация в браузере для демо |
| Orchestration | LangGraph | Stateful-агенты, checkpointer, условные переходы |
| Reranker | bge-reranker-v2-m3 | Точность гибридного retrieval |
| Guardrails | Presidio + собственный фильтр | PII, prompt injection, on-prem |
| Observability | OTel + Jaeger + Prometheus/Grafana | Трейсы, метрики токенов/сек, latency |
| Secrets | HashiCorp Vault (dev) | Управление секретами |

## Аппаратные профили

| Профиль | GPU | Модель | Назначение |
|---|---|---|---|
| **Демо / MVP** | RTX 4060 Ti 16GB | Qwen2.5-VL-7B-Instruct-AWQ | Проверка функциональности end-to-end |
| **Production (ориентир)** | 2× A100 80GB / H100 80GB | Qwen2.5-VL-32B/72B-AWQ | Целевое масштабирование |

Детали и trade-off — в [`docs/adr/0001-stack-selection.md`](docs/adr/0001-stack-selection.md).

## Структура репозитория

├── infra/ # docker-compose, Helm, Vault, observability  
├── backend/ # FastAPI, LangGraph-агенты, ingestion, guardrails, RBAC  
├── docs/ # ADD, ADR, диаграммы  
└── data/ # локальные датасеты (не коммитятся)  

## Быстрый старт

> Раздел заполняется по мере готовности инфраструктуры.

```bash
# TODO: docker compose up
```

## Документация

[ADD — Architecture Description Document](docs/ADD.md)

[ADR — Architecture Decision Records](docs/adr/)

[Диаграммы](docs/diagrams/)

[Measurement Checklist](docs/measurements-checklist.md)

## Лицензия

[MIT](LICENSE)
