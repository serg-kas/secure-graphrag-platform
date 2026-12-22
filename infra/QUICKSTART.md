# Quick Start — Infrastructure

Краткое руководство по запуску и проверке инфраструктурного слоя
**secure-graphrag-platform**.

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

**Если п.2 падает** — установить `nvidia-container-toolkit`:

```bash
sudo apt install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

Повторить п.2 — должно работать.

---

## Запуск (5 команд)

```bash
cd secure-graphrag-platform/infra

# 1. Веса модели (на машине С интернетом, затем скопировать ./models/ на этот хост)
make pull-model
# → ./models/Qwen2.5-VL-7B-Instruct-AWQ/

# 2. Конфиг
cp .env.example .env
# отредактировать .env: POSTGRES_PASSWORD, NEO4J_PASSWORD, VAULT_ROOT_TOKEN,
#                        JWT_SECRET, GRAFANA_ADMIN_PASSWORD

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
curl -sI http://localhost:9090  | head -1   # Prometheus → HTTP/1.1 302
```

---

## Опционально: проверить air-gap

```bash
docker exec sgrag-qdrant sh -c 'wget -T 3 -qO- https://example.com || echo "AIR-GAP OK"'
```

Ожидаемо: `AIR-GAP OK` (нет выхода в интернет из контейнера).

---

## Известные особенности (это норма)

| Что | Ожидаемо |
|---|---|
| `neo4j-init` в `exited 0` | Норма — одноразовый сервис, применил constraints |
| Vault теряет секреты после рестарта | Dev mode in-memory; для демо ок |
| Grafana пустая | Дашборды появятся после первых замеров (MC-01…MC-04) |
| Первый старт vLLM 2–4 мин | `start_period: 180s` в healthcheck |
| Neo4j metrics не скрейпятся | Требует включения в `neo4j.conf`, отложено |

---

## Если что-то упало

```bash
# Логи конкретного сервиса
docker logs sgrag-vllm --tail=100
docker logs sgrag-neo4j --tail=50
docker logs sgrag-postgres --tail=50

# Перезапустить один сервис
docker compose restart vllm

# Полный сброс (удалит volumes и веса — DESTRUCTIVE)
make reset
```

| Симптом | Причина | Решение |
|---|---|---|
| `vllm` unhealthy > 5 мин | OOM или модель не найдена | `docker logs sgrag-vllm`; снизить `--gpu-memory-utilization` до `0.80`; проверить `./models/` |
| `neo4j-init` failed | Neo4j ещё не был готов | `make init-neo4j` (после `healthy` у neo4j) |
| Порт занят | Что-то слушает 5432/8000/etc | `sudo lsof -i :8000`; правки в `docker-compose.yml` |
| `nvidia-smi` внутри vLLM не работает | toolkit не настроен | см. «Предварительно» п.2 |
| Vault потерял секреты | Dev mode in-memory | Пересоздать секреты или перейти на persistent (`vault/config.hcl`) |

---

## Остановка

```bash
make down      # остановить, volumes сохраняются
make reset     # остановить + удалить volumes + веса (DESTRUCTIVE)
```

---

## Итого

- **5 команд** на запуск.
- **7 проверок** — все должны пройти.
- Если все 7 прошли — инфраструктура развёрнута корректно.

