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

```
├── infra/          # docker-compose, Vault, observability, init-скрипты БД
│   ├── docker-compose.yml
│   ├── postgres/init/      # схема PostgreSQL (ADD §8.1)
│   ├── neo4j/init/         # constraints + seed ролей (ADD §8.3)
│   ├── vault/
│   ├── observability/      # OTel, Prometheus, Grafana
│   └── models/             # веса модели (gitignored, air-gap)
├── backend/        # FastAPI, LangGraph-агенты, ingestion, guardrails, RBAC
│   ├── api/
│   ├── agents/
│   ├── ingestion/
│   ├── guardrails/
│   ├── rbac/
│   └── tests/
├── docs/           # ADD, ADR, чек-лист замеров
│   ├── ADD.md
│   ├── measurements-checklist.md
│   ├── adr/
│   └── diagrams/
└── data/           # локальные датасеты (gitignored)
```

## Быстрый старт

```
> **Статус:** инфраструктурный слой (`/infra`) готов — БД, vLLM, Vault,
> Observability поднимаются. App-контейнеры (`orchestrator`, `frontend`,
> `ingestion`, `guardrails`, `auth`, `api-gateway`) — в разработке, будут
> добавлены в `docker-compose.yml` по мере реализации `/backend`.
```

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

> `.env` в `.gitignore` — не коммитится. В production секреты — только из Vault
> (см. [ADD §6.6](docs/ADD.md)), `.env` — для demo-профиля.

### 3. Запуск стека

```bash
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
| Neo4j Browser | http://localhost:7474 | ✅ работает |
| PostgreSQL | `localhost:5432` | ✅ работает |
| vLLM | http://localhost:8000 | ✅ работает |
| Vault (dev) | http://localhost:8200 | ✅ работает |
| Jaeger UI | http://localhost:16686 | ✅ работает |
| Prometheus | http://localhost:9090 | ✅ работает |
| Grafana | http://localhost:3000 | ✅ работает |
| Orchestrator / API Gateway | — | ⏳ в разработке |
| Frontend | — | ⏳ в разработке |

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

## Документация

- [ADD — Architecture Description Document](docs/ADD.md)
- [ADR — Architecture Decision Records](docs/adr/)
- [Measurement Checklist](docs/measurements-checklist.md)
- [Infrastructure README](infra/README.md)

---

## Лицензия

[MIT](LICENSE)
