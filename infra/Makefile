.PHONY: help up up-no-gpu down reset logs ps restart pull-model init-neo4j check-gpu

help:
	@echo "secure-graphrag-platform — infra commands"
	@echo ""
	@echo "  make up             — start full stack (requires NVIDIA GPU)"
	@echo "  make up-no-gpu      — start stack WITHOUT vLLM (EchoLLM fallback; works end-to-end)"
	@echo "  make down           — stop stack (keep volumes)"
	@echo "  make reset          — stop stack + remove volumes (DESTRUCTIVE)"
	@echo "  make logs           — follow logs"
	@echo "  make ps             — list services"
	@echo "  make restart        — restart all services"
	@echo "  make pull-model     — download Qwen2.5-VL-7B-AWQ into ./models (needs internet)"
	@echo "  make init-neo4j     — apply Neo4j constraints manually"
	@echo "  make check-gpu      — verify NVIDIA GPU is visible to Docker"
	@echo ""
	@echo "  NOTE: 'up-no-gpu' is for partial infra verification ONLY."
	@echo "        It is NOT the demo mode: vLLM, agent, and frontend are unavailable."

# --- full stack (requires GPU) ----------------------------------------------

up:
	docker compose up -d

# --- partial stack (no vLLM) — for infra verification only -----------------

up-no-gpu:
	@echo "⚠️  Partial start: vLLM is NOT started (EchoLLM fallback is used)."
	@echo "    Full stack minus real LLM — works end-to-end for RBAC / GraphRAG / UI checks."
	@echo "    See infra/QUICKSTART.md → «Без NVIDIA GPU»."
	docker compose up -d \
		qdrant neo4j neo4j-init postgres vault \
		otel-collector jaeger prometheus grafana \
		api frontend

# --- lifecycle --------------------------------------------------------------

down:
	docker compose down

reset:
	docker compose down -v
	rm -rf ./models/Qwen2.5-VL-7B-Instruct-AWQ

restart:
	docker compose restart

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps -a

# --- helpers ----------------------------------------------------------------

# Run ONCE on a machine WITH internet, then copy ./models to the air-gapped host
pull-model:
	huggingface-cli download Qwen/Qwen2.5-VL-7B-Instruct-AWQ \
		--local-dir ./models/Qwen2.5-VL-7B-Instruct-AWQ

init-neo4j:
	docker compose run --rm neo4j-init

# Verify NVIDIA GPU is visible to Docker (requires nvidia-container-toolkit)
check-gpu:
	@echo "→ nvidia-smi:"
	@nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader || \
		(echo "  ❌ nvidia-smi failed: no NVIDIA driver / GPU"; exit 1)
	@echo "→ docker --gpus all:"
	@docker run --rm --gpus all nvidia/cuda:12.4.0-base-ubuntu22.04 \
		nvidia-smi --query-gpu=name,memory.total --format=csv,noheader || \
		(echo "  ❌ Docker cannot see GPU: nvidia-container-toolkit not configured"; exit 1)
	@echo "✅ GPU visible to Docker"