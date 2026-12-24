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
- [Что дальше](#что-дальше)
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
Ключевые решения зафиксированы в ADR:

| ADR | Решение |
|---|---|
| [ADR-001](docs/adr/0001-stack-selection.md) | Выбор стека (vLLM, Qdrant, Neo4j, LangGraph) |
| [ADR-002](docs/adr/0002-graphrag.md) | GraphRAG vs vector-only |
| [ADR-003](docs/adr/0003-rbac.md) | RBAC: payload-теги + `CAN_ACCESS` |
| [ADR-004](docs/adr/0004-langgraph.md) | LangGraph: состояния, циклы, checkpointer |
| [ADR-005](docs/adr/0005-model.md) | Модель: Qwen2.5-VL vs текстовая LLM + OCR |

Разделы ADD:
- §3 C4 Level 1 (Context), §4 Level 2 (Container), §5 Level 3 (Component)
- §6 Deployment Diagram (сегментация сети, GPU, Vault)
- §7 Sequence Diagram (сложный запрос: Guardrails → Rerank → Agent Loop → Tools → Response)
- §8 ER Diagram (векторы, чанки, сессии, логи, RBAC)
- §9 Data Flow

Все диаграммы — inline в [`docs/ADD.md`](docs/ADD.md) в формате Mermaid.

## Технологический стек

> Обоснование выбора и trade-off — в [ADR-001](docs/adr/0001-stack-selection.md).
> Модель — [ADR-005](docs/adr/0005-model.md). GraphRAG — [ADR-002](docs/adr/0002-graphrag.md).
> RBAC — [ADR-003](docs/adr/0003-rbac.md). LangGraph — [ADR-004](docs/adr/0004-langgraph.md).

| Слой | Компонент | Обоснование |
|---|---|---|
| LLM Serving | vLLM + AWQ | PagedAttention, continuous batching, нативная поддержка VLM |
| Модель | Qwen2.5-VL-7B-Instruct-AWQ | Мультимодальность, русский OCR, помещается в 16 ГБ VRAM |
| Embeddings | bge-m3 | Русский, dense+sparse, контекст 8K, on-prem |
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

Детали и trade-off — в [ADR-001 §3](docs/adr/0001-stack-selection.md#3-аппаратные-профили).

## Структура репозитория

```
.
├── README.md
├── LICENSE
├── .gitignore
├── infra/          # docker-compose, Vault, observability, init-скрипты БД
│   ├── docker-compose.yml
│   ├── postgres/init/      # схема PostgreSQL (ADD §8.1)
│   ├── neo4j/init/         # constraints + seed ролей (ADD §8.3)
│   ├── vault/
│   ├── observability/      # OTel, Prometheus, Grafana
│   └── models/             # веса модели (gitignored, air-gap)
├── backend/           # FastAPI, LangGraph-агенты, ingestion, guardrails, RBAC
│   ├── shared/        # config, logging, OTel, embedder
│   ├── rbac/          # Qdrant/Neo4j RBAC-фильтры
│   ├── ingestion/     # PDF-парсер, чанкер, ACL, writers, pipeline
│   ├── guardrails/    # PII, prompt injection, citation check
│   ├── orchestrator/  # LangGraph-агент (state, nodes, graph)
│   ├── api/           # FastAPI Gateway (JWT, /chat, SSE)
│   ├── frontend/      # Streamlit UI
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── README.md
├── docs/           # ADD, ADR, чек-лист замеров
│   ├── ADD.md
│   ├── measurements-checklist.md
│   ├── adr/
│   └── diagrams/
└── data/           # локальные датасеты (gitignored)
```

## Быстрый старт

### Требования

| Компонент | Версия | Проверка |
|---|---|---|
| Docker Engine | ≥ 24 | `docker --version` |
| Docker Compose | v2 | `docker compose version` |
| NVIDIA driver | ≥ 550 | `nvidia-smi` |
| CUDA | ≥ 12.4 | `nvidia-smi` (CUDA Version) |
| nvidia-container-toolkit | — | `docker run --rm --gpus all nvidia/cuda:12.4.0-base-ubuntu22.04 nvidia-smi` |
| GPU | RTX 4060 Ti 16GB (демо) | `nvidia-smi` |

Установка `nvidia-container-toolkit` (Ubuntu 22.04):

```bash
sudo apt install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

### 1. Подготовка весов модели (air-gapped)

Платформа работает **без интернета**. Веса `Qwen2.5-VL-7B-Instruct-AWQ`
готовятся на машине с интернетом и переносятся на air-gapped хост.

```bash
# На машине С интернетом:
pip install -U "huggingface_hub[cli]"
cd infra
make pull-model
# → infra/models/Qwen2.5-VL-7B-Instruct-AWQ/

# Скопировать infra/models/ на air-gapped хост (USB / внутренний share)
```

> vLLM запускается с `HF_HUB_OFFLINE=1` и `--model /models/...` — сетевых
> обращений нет. Проверка: `docker logs sgrag-vllm` не содержит попыток
> скачивания.

### 2. Настройка окружения

```bash
cd infra
cp .env.example .env
```

Отредактируйте `.env` — задайте пароли:

```env
POSTGRES_PASSWORD=<сильный-пароль>
NEO4J_PASSWORD=<сильный-пароль>
VAULT_ROOT_TOKEN=<dev-токен>
JWT_SECRET=<секрет-подписи>
GRAFANA_ADMIN_PASSWORD=<пароль>
```
или сгенерируйте пароли утилитой gen-env.sh
(см. [QUICKSTART.md](infra/QUICKSTART.md))

> `.env` в `.gitignore` — не коммитится. В production секреты — только из Vault
> (см. [ADD §6.6](docs/ADD.md#66-управление-секретами-vault)), `.env` — для demo-профиля.

### 3. Запуск стека

```bash
make help      # список всех команд
make up        # docker compose up -d
make ps        # ждать, пока все сервисы "healthy"
```

Первый старт vLLM занимает **2–4 минуты** (AWQ init + загрузка модели).
Healthcheck имеет `start_period: 180s`.

### 4. Проверка

```bash
# Qdrant
curl -s http://localhost:6333/healthz

# vLLM (OpenAI-совместимый API)
curl -s http://localhost:8000/v1/models

# PostgreSQL — схема применена
docker exec sgrag-postgres psql -U sgrag -d sgrag -c "\dt"
# Ожидается: users, roles, user_roles, permissions, documents,
#            document_chunks, ingestion_jobs, sessions, audit_logs, audit_events

# Neo4j — constraints применены
docker exec sgrag-neo4j cypher-shell -u neo4j -p "$NEO4J_PASSWORD" \
    "SHOW CONSTRAINTS;"

# Observability
open http://localhost:16686   # Jaeger UI
open http://localhost:9090/targets   # Prometheus targets
open http://localhost:3000    # Grafana (admin / $GRAFANA_ADMIN_PASSWORD)
```

### 5. Доступные сервисы

| Сервис | URL (localhost) | Статус |
|---|---|---|
| Qdrant | http://localhost:6333 | ✅ работает |
| Neo4j Browser | http://localhost:7474 | ✅ работает (`neo4j` / `$NEO4J_PASSWORD`) |
| PostgreSQL | `localhost:5432` | ✅ работает (`sgrag` / `$POSTGRES_PASSWORD`) |
| vLLM | http://localhost:8000 | ✅ работает (только с GPU) |
| Vault (dev) | http://localhost:8200 | ✅ работает (token: `$VAULT_ROOT_TOKEN`) |
| Jaeger UI | http://localhost:16686 | ✅ работает |
| Prometheus | http://localhost:9090 | ✅ работает |
| Grafana | http://localhost:3000 | ✅ работает (`admin` / `$GRAFANA_ADMIN_PASSWORD`) |
| **API Gateway** | http://localhost:8080 | ✅ работает |
| **Frontend** | http://localhost:8501 | ✅ работает |

### 6. Остановка и сброс

```bash
make down      # остановить (volumes сохраняются)
make reset     # остановить + удалить volumes + веса (DESTRUCTIVE)
```

### Troubleshooting

| Симптом | Решение |
|---|---|
| `vllm` unhealthy > 3 мин | `docker logs sgrag-vllm`; OOM → снизить `--gpu-memory-utilization` до `0.80` или добавить `--cpu-offload-gb 4` |
| `neo4j-init` failed | `make init-neo4j` после того, как `neo4j` стал healthy |
| Порт занят | Правки в `infra/docker-compose.yml` (порты привязаны к `127.0.0.1`) |
| `nvidia-smi` внутри vLLM не работает | `nvidia-container-toolkit` не настроен — см. Требования |
| Vault потерял секреты после рестарта | Dev-режим in-memory; для persistent — `infra/vault/config.hcl` |

> Подробности по инфраструктуре — в [`infra/README.md`](infra/README.md).
> Чек-лист замеров после запуска — в
> [`docs/measurements-checklist.md`](docs/measurements-checklist.md) (MC-01…MC-04).

---

## Что дальше

После запуска инфраструктуры:
- Замеры — [Measurement Checklist](docs/measurements-checklist.md) (MC-01…MC-04)
- Реализация `/backend` — в разработке

---

## Документация

- [ADD — Architecture Description Document](docs/ADD.md)
- [ADR — Architecture Decision Records](docs/adr/)
- [Measurement Checklist](docs/measurements-checklist.md)
- [Infrastructure README](infra/README.md)

---

## Лицензия

[MIT](LICENSE)
