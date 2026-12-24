# Quick Start — Infrastructure

Краткое руководство по запуску и проверке инфраструктурного слоя **secure-graphrag-platform**.

> Полная документация — в [главном README](../README.md) и [infra/README.md](README.md).
> Этот файл — только последовательность действий и ожидаемый результат.

---

## Предварительно

Проверить три пункта:

```bash
# 1. GPU и драйвер
nvidia-smi
# Ожидаемо: RTX 4060 Ti 16GB, CUDA ≥ 12.4

# 2. Docker видит GPU
docker run --rm --gpus all nvidia/cuda:12.4.0-base-ubuntu22.04 nvidia-smi
# Ожидаемо: таблица GPU внутри контейнера

# 3. Docker Compose v2
docker compose version
# Ожидаемо: Docker Compose version v2.x.x
```

Или одной командой:

```bash
cd secure-graphrag-platform/infra
make check-gpu
```

**Если п.2 падает** — установить `nvidia-container-toolkit`:

```bash
sudo apt install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

Повторить `make check-gpu` — должно быть `✅ GPU visible to Docker`.

> **Нет NVIDIA GPU?** См. раздел [«Без NVIDIA GPU (частичная проверка)»](#без-nvidia-gpu-частичная-проверка).
> Это режим только для проверки инфраструктуры, **не для демо**.

---

## Запуск (5 команд)

```bash
cd secure-graphrag-platform/infra

# 1. Веса модели (на машине С интернетом, затем скопировать ./models/ на этот хост)
make pull-model
# → ./models/Qwen2.5-VL-7B-Instruct-AWQ/

# 2. Конфиг — сгенерировать .env с криптостойкими паролями
chmod +x scripts/gen-env.sh
./scripts/gen-env.sh
set -a; source .env; set +a

# 3. Поднять
make up

# 4. Ждать healthy (vLLM грузится 2–4 мин)
make ps
```

**Ожидаемо в `make ps`:** все сервисы `healthy`, кроме `neo4j-init` — он
`exited 0` (одноразовый, применил constraints и завершился).

Если `make ps` не показал `healthy` для vLLM через 5 минут — см. «Если что-то упало».

---

## Проверка (7 команд — все должны пройти)

> Команды ниже используют `$NEO4J_PASSWORD` и `$VAULT_ROOT_TOKEN`.
> Если они пустые — выполните `set -a; source .env; set +a` из папки `infra/`.

### 1. Qdrant

```bash
curl -s http://localhost:6333/healthz
```

Ожидаемо: `healthz check passed`

### 2. Neo4j — constraints

```bash
docker exec sgrag-neo4j cypher-shell -u neo4j -p "$NEO4J_PASSWORD" "SHOW CONSTRAINTS;"
```

Ожидаемо: 5 constraints (`doc_id_unique`, `chunk_id_unique`, `entity_id_unique`,
`concept_id_unique`, `role_name_unique`).

### 3. PostgreSQL — схема

```bash
docker exec sgrag-postgres psql -U sgrag -d sgrag -c "\dt"
```

Ожидаемо 10 таблиц:
`users`, `roles`, `user_roles`, `permissions`, `documents`, `document_chunks`,
`ingestion_jobs`, `sessions`, `audit_logs`, `audit_events`.

### 4. vLLM — модель загружена

```bash
curl -s http://localhost:8000/v1/models | grep -o '"id":"[^"]*"'
```

Ожидаемо: `"id":"qwen2.5-vl-7b"`

### 5. vLLM — реальная генерация (проверка GPU)

```bash
curl -s http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen2.5-vl-7b","messages":[{"role":"user","content":"Say OK"}],"max_tokens":5}'
```

Ожидаемо: JSON с `choices[0].message.content` ≈ `"OK"`.

### 6. Vault — доступен

```bash
curl -s -H "X-Vault-Token: $VAULT_ROOT_TOKEN" http://localhost:8200/v1/sys/health
```

Ожидаемо: `{"initialized":true,...}`

### 7. Observability — UI открываются

```bash
curl -sI http://localhost:16686 | head -1   # Jaeger     → HTTP/1.1 200
curl -sI http://localhost:3000  | head -1   # Grafana    → HTTP/1.1 302
curl -sI http://localhost:9090/-/healthy | head -1   # Prometheus → HTTP/1.1 200 OK
```

---

## Air-gap: как это проверяется

> **Air-gap — свойство окружения развёртывания (сегмент сети + хост), а не
> контейнера.** Docker-контейнеры по умолчанию наследуют сетевой доступ хоста
> через NAT. Поэтому `docker exec ... wget https://example.com` проверяет
> **наличие интернета на хосте**, а не изоляцию платформы.

### На изолированном хосте (production / демо в закрытом контуре)

```bash
# С хоста — должно быть недоступно
curl -sS --max-time 3 https://example.com >/dev/null && echo "INTERNET" || echo "AIR-GAP OK"
# → AIR-GAP OK (нет default route / firewall DROP)
```

### На машине с интернетом

Проверка air-gap **невозможна** — хост имеет интернет, контейнеры его наследуют.
Это нормально для dev-стенда. Air-gap подтверждается документально и кодом:

- `HF_HUB_OFFLINE=1` + `TRANSFORMERS_OFFLINE=1` в vLLM (веса из локального зеркала)
- `--model /models/...` — никаких обращений к HuggingFace
- Отсутствие внешних API в коде (проверяется ревью)

### Что НЕ является проверкой air-gap

- `docker exec sgrag-qdrant sh -c 'wget ... || echo "AIR-GAP OK"'` — в образе
  Qdrant нет `wget`, выведет `AIR-GAP OK` из-за `wget: not found`.
- `docker exec sgrag-prometheus sh -c 'wget https://example.com'` на машине с
  интернетом — покажет `INTERNET ACCESSIBLE`, потому что хост имеет интернет.

---

## Без NVIDIA GPU (EchoLLM fallback)

> ⚠️ **Это не полноценное демо** — vLLM не запускается, модель не работает.
> Но весь остальной стек работает end-to-end: ingestion, Qdrant, Neo4j,
> RBAC-фильтры, LangGraph-агент, FastAPI Gateway, Streamlit UI — с **EchoLLM**
> (детерминированный fallback вместо LLM). Достаточно для проверки
> инфраструктуры, RBAC и GraphRAG.

### Запуск без GPU

```bash
cd secure-graphrag-platform/infra

./scripts/gen-env.sh
set -a; source .env; set +a

make up-no-gpu
make ps
```

`make up-no-gpu` поднимает: `qdrant`, `neo4j`, `neo4j-init`, `postgres`,
`vault`, `otel-collector`, `jaeger`, `prometheus`, `grafana`, **`api`**,
**`frontend`**. `sgrag-vllm` отсутствует — это ожидаемо.

### Что проверять

| # | Проверка | Ожидаемо |
|---|---|---|
| 1 | Qdrant `/healthz` | ✅ `healthz check passed` |
| 2 | Neo4j `SHOW CONSTRAINTS` | ✅ 5 constraints |
| 3 | PostgreSQL `\dt` | ✅ 10 таблиц |
| 4 | vLLM `/v1/models` | ⏭ **пропустить** |
| 5 | vLLM генерация | ⏭ **пропустить** |
| 6 | Vault `/v1/sys/health` | ✅ `{"initialized":true,...}` |
| 7 | Jaeger / Grafana / Prometheus | ✅ 200 / 302 / 200 (`/-/healthy`) |
| 8 | **API `/healthz`** | ✅ `{"status":"ok"}` |
| 9 | **API login + chat (EchoLLM)** | ✅ ответ с `[ECHO]` |
| 10 | **RBAC end-to-end** | ✅ `bob` не видит секрет |
| 11 | **Frontend UI** | ✅ http://localhost:8501 открывается |

### Проверка API + RBAC (без GPU)

```bash
set -a; source .env; set +a

# 8. API healthz
curl -s http://localhost:8080/healthz

# 9. Login → token
ALICE=$(curl -s -X POST http://localhost:8080/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","password":"alice-pass"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

BOB=$(curl -s -X POST http://localhost:8080/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"bob","password":"bob-pass"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 10. Chat: alice (finance) — если есть ingestion, увидит; без ingestion — «Недостаточно информации»
curl -s -X POST http://localhost:8080/chat \
  -H "Authorization: Bearer $ALICE" \
  -H "Content-Type: application/json" \
  -d '{"query":"тестовый запрос"}' | python3 -m json.tool

# 11. Frontend
curl -sI http://localhost:8501 | head -1
```

### Проверка RBAC end-to-end (как в интеграционных тестах)

```bash
cd ~/bin-new/secure-graphrag-platform/backend
source .venv/bin/activate

export NEO4J_PASSWORD=$(grep '^NEO4J_PASSWORD=' ../infra/.env | cut -d= -f2)
export POSTGRES_DSN="postgresql://sgrag:$(grep '^POSTGRES_PASSWORD=' ../infra/.env | cut -d= -f2)@localhost:5432/sgrag"

pytest orchestrator/ -m integration -v
# → 3 passed: finance видит, viewer НЕ видит, пустые роли fail-closed
```

### Что это доказывает

- БД-схемы (PostgreSQL, Neo4j, Qdrant) применяются корректно.
- Vault работает, секреты доступны.
- Observability-стек поднимается.
- **RBAC-фильтры работают end-to-end** (TC-01 из ADR-003).
- **API и Frontend работают** (с EchoLLM).
- **LangGraph-агент проходит полный цикл**: guard_in → planner → retrieve → graph_expand → rerank → generate → reflect → guard_out.

### Что это НЕ доказывает

- Качество реальной LLM (vLLM / Qwen2.5-VL) — только на машине с GPU.
- Качество русского OCR (VLM) — там же.

---

## Известные особенности (это норма)

| Что | Ожидаемо |
|---|---|
| `neo4j-init` в `exited 0` | Норма — одноразовый сервис, применил constraints |
| Vault теряет секреты после рестарта | Dev mode in-memory; для демо ок |
| Grafana пустая | Дашборды появятся после первых замеров (MC-01…MC-04) |
| Первый старт vLLM 2–4 мин | `start_period: 180s` в healthcheck |
| Neo4j metrics не скрейпятся | Требует включения в `neo4j.conf`, отложено |
| Neo4j healthcheck | `wget`, не `curl`/`cypher-shell` (curl нет в образе, cypher-shell не успевает в timeout) |
---

## Если что-то упало

```bash
# Логи конкретного сервиса
docker logs sgrag-vllm --tail=100
docker logs sgrag-neo4j --tail=50
docker logs sgrag-postgres --tail=50

# Перезапустить один сервис
docker compose restart vllm

# Проверить GPU
make check-gpu

# Полный сброс (удалит volumes и веса — DESTRUCTIVE)
make reset
```

| Симптом | Причина | Решение |
|---|---|---|
| `vllm` unhealthy > 5 мин | OOM или модель не найдена | `docker logs sgrag-vllm`; снизить `--gpu-memory-utilization` до `0.80`; проверить `./models/` |
| `neo4j-init` failed | Neo4j ещё не был готов | `make init-neo4j` (после `healthy` у neo4j) |
| Порт занят | Что-то слушает 5432/8000/etc | `sudo lsof -i :8000`; правки в `docker-compose.yml` |
| `nvidia-smi` внутри vLLM не работает | toolkit не настроен | см. «Предварительно» п.2 / `make check-gpu` |
| Vault потерял секреты | Dev mode in-memory | Пересоздать секреты или перейти на persistent (`vault/config.hcl`) |
| `make up` падает на `vllm` | Нет GPU | Это ожидаемо без NVIDIA — см. «Без NVIDIA GPU» |

---

## Остановка

```bash
make down      # остановить, volumes сохраняются
make reset     # остановить + удалить volumes + веса (DESTRUCTIVE)
```

---

## Итого

- **5 команд** на запуск (полный стек, с GPU).
- **7 проверок** — все должны пройти.
- **Без GPU**: `make up-no-gpu` + 5 проверок из 7 (пропустить vLLM) + air-gap.
- Если все проверки прошли — инфраструктура развёрнута корректно.
