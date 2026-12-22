# Infrastructure

On-premise / air-gapped infrastructure for **secure-graphrag-platform**.
Mirrors [ADD §6](../docs/ADD.md) (Deployment) and [ADD §9](../docs/ADD.md) (Data Flow).

> **Быстрый старт и проверка — в [QUICKSTART.md](QUICKSTART.md).**

> **Запуск, проверка и troubleshooting — в [главном README](../README.md#быстрый-старт).**
> Этот файл — детали инфраструктурного слоя: версии образов, структура папки,
> Docker-сети, известные ограничения.

## Services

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

App containers (`orchestrator`, `guardrails`, `auth`, `ingestion`,
`api-gateway`, `frontend`) are added as they are implemented — see commented
blocks in `docker-compose.yml`.

## Layout

```
infra/
├── docker-compose.yml          # all services, networks, volumes
├── Makefile                    # up / down / reset / pull-model / init-neo4j
├── .env.example                # copy to .env, set passwords
├── postgres/init/              # 001_schema.sql (ADD §8.1)
├── neo4j/init/                 # 001_constraints.cypher (ADD §8.3)
├── vault/config.hcl            # persistent mode (dev mode is default)
├── observability/
│   ├── otel-collector/config.yaml
│   ├── prometheus/prometheus.yml
│   └── grafana/provisioning/   # datasources + dashboards
└── models/                     # model weights (gitignored, air-gap)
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

## `.env` generation

```bash
./scripts/gen-env.sh              # create .env with strong random passwords
./scripts/gen-env.sh --print      # preview without writing
./scripts/gen-env.sh --force      # overwrite existing .env
```
gen-env.sh uses openssl rand for all secrets, writes infra/.env with
chmod 600, and refuses to overwrite an existing file without --force.
Demo secrets only. In production — Vault (ADD §6.6).


## Known caveats

- **Vault dev mode** is in-memory: data lost on container restart. For persistent mode, see `vault/config.hcl`.
- **Versions are pinned** as of late 2025 — check for updates at install time.
- **Neo4j metrics** not scraped yet (requires enabling in `neo4j.conf`).
- **Grafana dashboards** empty until first measurements (see [docs/measurements-checklist.md](../docs/measurements-checklist.md)).
- **GPU OOM**: if vLLM fails to start, lower `--gpu-memory-utilization` to `0.80` or add `--cpu-offload-gb 4`.
- **`neo4j-init` is one-shot**: if it fails, re-run `make init-neo4j` after Neo4j is healthy.

