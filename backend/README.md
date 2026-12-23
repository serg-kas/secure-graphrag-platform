# Backend

Сервисы платформы: `ingestion`, `rbac`, `orchestrator`, `guardrails`, `api`,
`frontend`. Все используют общий `shared/` (config, logging, otel).

## Установка (dev)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -e ".[dev]"
```

OCR-fallback (PaddleOCR) — опционально:

```bash
pip install -e ".[ocr]"
```

## Конфиг

Настройки читаются из env / `.env` (см. `shared/config.py`). В Docker Compose
передаются через `docker-compose.yml` (`environment:`). Для локального запуска
создайте `backend/.env` или экспортируйте переменные:

```bash
export QDRANT_URL=http://localhost:6333
export NEO4J_URI=bolt://localhost:7687
export NEO4J_USER=neo4j
export NEO4J_PASSWORD=...        # из infra/.env
export POSTGRES_DSN=postgresql://sgrag:...@localhost:5432/sgrag
export VLLM_URL=http://localhost:8000
export VLLM_MODEL=qwen2.5-vl-7b
export JWT_SECRET=...            # сгенерировать: openssl rand -hex 32
```

## Тесты / линт

```bash
pytest
ruff check .
mypy .
```

## Структура

| Пакет | Назначение |
|---|---|
| `shared/` | config, logging, otel |
| `rbac/` | фильтры Qdrant/Neo4j по `acl_tags` |
| `ingestion/` | парсинг PDF/сканов, чанкинг, VLM NER/RE, запись в БД |
| `orchestrator/` | LangGraph-агент |
| `guardrails/` | PII, prompt injection, citation check |
| `api/` | FastAPI Gateway |
| `frontend/` | Streamlit UI |


---

## Проверка, что скелет рабочий

Если не настраивали окружение, то настраиваем:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -U pip
pip install -e ".[dev]"
```
Далее пробуем:

```bash
# 1. Импорты
python -c "from shared.config import get_settings; s = get_settings(); print(s.qdrant_url, s.vllm_model)"

# 2. Логирование
python -c "from shared.logging import setup_logging, get_logger; setup_logging(); get_logger('x').info('ok')"

# 3. OTel (соберётся, даже если collector недоступен)
python -c "from shared.otel import setup_tracing, get_tracer; setup_tracing(); t = get_tracer('x'); print('tracer ok')"

# 4. Линт
ruff check .
```

Ожидаемо: импорты работают, `tracer ok`, `ruff` — без ошибок.
