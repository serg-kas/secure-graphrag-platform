# Infrastructure

On-premise / air-gapped infrastructure for **secure-graphrag-platform**.
Mirrors [ADD §6](../docs/ADD.md) (Deployment) and [ADD §9](../docs/ADD.md) (Data Flow).

## What's here

| Service | Image | Port (localhost) | Purpose |
|---|---|---|---|
| **Qdrant** | `qdrant/qdrant:v1.15.0` | 6333, 6334 | Vector DB + `acl_tags` payload |
| **Neo4j** | `neo4j:5.26-community` | 7474, 7687 | Graph DB |
| **PostgreSQL** | `postgres:16-alpine` | 5432 | Metadata, users/roles, audit |
| **vLLM** | `vllm/vllm-openai:latest` | 8000 | Qwen2.5-VL-7B-AWQ (GPU) |
| **Vault** | `hashicorp/vault:1.18` | 8200 | Secrets (dev mode) |
| **OTel Collector** | `otel/opentelemetry-collector-contrib:0.115.0` | 4317, 4318 | Traces/metrics intake |
| **Jaeger** | `jaegertracing/all-in-one:1.62.0` | 16686 | Distributed tracing UI |
| **Prometheus** | `prom/prometheus:v3.0.0` | 9090 | Metrics |
| **Grafana** | `grafana/grafana:11.4.0` | 3000 | Dashboards |

App containers (orchestrator, guardrails, auth, ingestion, api-gateway,
frontend) are added as they are implemented — see commented blocks in
`docker-compose.yml`.

## Prerequisites

1. **Docker Engine ≥ 24** + **Docker Compose v2**.
2. **NVIDIA driver ≥ 550**, **CUDA ≥ 12.4**, **nvidia-container-toolkit**:

   ```bash
   # Ubuntu 22.04
   sudo apt install -y nvidia-container-toolkit
   sudo nvidia-ctk runtime configure --runtime=docker
   sudo systemctl restart docker
   ```

   Verify: `docker run --rm --gpus all nvidia/cuda:12.4.0-base-ubuntu22.04 nvidia-smi`

3. **Model weights** (air-gapped — see below).

## Air-gapped model preparation

The host may have **no internet**. Prepare weights on a machine that does:

```bash
# On a machine WITH internet:
pip install -U "huggingface_hub[cli]"
huggingface-cli download Qwen/Qwen2.5-VL-7B-Instruct-AWQ \
    --local-dir ./models/Qwen2.5-VL-7B-Instruct-AWQ

# Copy ./models/ to the air-gapped host (USB, internal share, etc.)
```

The vLLM container loads from `/models/Qwen2.5-VL-7B-Instruct-AWQ`
(see `docker-compose.yml`). `HF_HUB_OFFLINE=1` is set — no network calls.

## First start

```bash
cp .env.example .env
# edit .env: set passwords, VAULT_ROOT_TOKEN, JWT_SECRET

docker compose up -d
docker compose ps           # wait until all "healthy"
```

Or with Make: `make up && make ps`.

First vLLM start takes **2–4 minutes** (AWQ init + model load). Healthcheck
has `start_period: 180s`.

## Verify

```bash
# Qdrant
curl -s http://localhost:6333/healthz

# Neo4j (UI)
open http://localhost:7474   # neo4j / $NEO4J_PASSWORD
# Constraints applied?
docker exec sgrag-neo4j cypher-shell -u neo4j -p "$NEO4J_PASSWORD" \
    "SHOW CONSTRAINTS;"

# PostgreSQL
docker exec sgrag-postgres psql -U sgrag -d sgrag -c "\dt"
# Expected: users, roles, user_roles, permissions, documents,
#           document_chunks, ingestion_jobs, sessions, audit_logs, audit_events

# vLLM
curl -s http://localhost:8000/v1/models

# Jaeger UI
open http://localhost:16686

# Prometheus
open http://localhost:9090/targets

# Grafana
open http://localhost:3000   # admin / $GRAFANA_ADMIN_PASSWORD
```

## Networks (ADD §6.5)

| Docker network | Subnet | Services |
|---|---|---|
| `dmz` | 172.20.10.0/24 | (future: frontend, api-gateway) |
| `control` | 172.20.20.0/24 | (future: orchestrator, guardrails, auth, ingestion) |
| `data` | 172.20.30.0/24 | qdrant, neo4j, postgres, vllm |
| `obs` | 172.20.40.0/24 | otel-collector, jaeger, prometheus, grafana |
| `secrets` | 172.20.50.0/24 | vault |

Data plane is **not** reachable from DMZ. Observability reaches data plane
for scraping/receiving (prometheus + otel-collector are on both `obs` and `data`).

## Known caveats

- **Vault dev mode** is in-memory: data lost on container restart. For persistent mode, see `vault/config.hcl`.
- **Versions are pinned** as of late 2025 — check for updates at install time.
- **Neo4j metrics** not scraped yet (requires enabling in `neo4j.conf`).
- **Grafana dashboards** empty until first measurements (see `docs/measurements-checklist.md`).
- **GPU OOM**: if vLLM fails to start, lower `--gpu-memory-utilization` to `0.80` or add `--cpu-offload-gb 4`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `vllm` unhealthy after 3 min | Check `docker logs sgrag-vllm`; OOM → reduce `--gpu-memory-utilization`; model path wrong → check `./models/` |
| `neo4j-init` failed | Re-run `make init-neo4j` after neo4j is healthy |
| Port already in use | Edit `docker-compose.yml` port mappings (127.0.0.1 only) |
| `nvidia-smi` inside vllm fails | nvidia-container-toolkit not configured — see Prerequisites |


---

## Как запустить

```bash
cd infra
cp .env.example .env
# отредактировать .env (пароли)

# 1. Подготовить веса (на машине с интернетом)
make pull-model
# скопировать ./models/ на air-gapped хост

# 2. Поднять стек
make up
make ps        # ждать "healthy"

# 3. Проверить
curl -s http://localhost:6333/healthz          # Qdrant
curl -s http://localhost:8000/v1/models        # vLLM
docker exec sgrag-postgres psql -U sgrag -d sgrag -c "\dt"
docker exec sgrag-neo4j cypher-shell -u neo4j -p "$NEO4J_PASSWORD" "SHOW CONSTRAINTS;"
```

---

## Что важно отметить

- **vLLM на 4060 Ti**: `--dtype float16` обязателен с `--quantization awq` (ADR-005 §5). `--max-num-seqs 2` — конкурентность демо. `start_period: 180s` — модель грузится 2–4 минуты.
- **Air-gap**: `HF_HUB_OFFLINE=1` + `TRANSFORMERS_OFFLINE=1` + `--model /models/...` — никаких сетевых обращений. Веса готовятся на машине с интернетом (`make pull-model`) и переносятся.
- **Сети** — ровно из ADD §6.5 (`dmz`, `control`, `data`, `obs`, `secrets`). Prometheus и OTel Collector подключены к `obs` + `data`, чтобы скрейпить vLLM/Qdrant — это имитация правила «Observability ← Data Plane: ALLOW» из §6.5.
- **neo4j-init** — одноразовый сервис, применяет constraints после `service_healthy`. Если упал — `make init-neo4j`.
- **Vault dev mode** — in-memory (потеря при рестарте). Для persistent — `vault/config.hcl` и смена `command:`. Для MVP демо это ок и задокументировано в ADD §6.6.
- **App-контейнеры** — закомментированы с `TODO`. Добавим, когда будет код: `auth`, `orchestrator`, `guardrails`, `ingestion`, `api-gateway`, `frontend`.
