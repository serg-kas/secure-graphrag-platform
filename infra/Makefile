.PHONY: help up down logs ps restart pull-model init-neo4j reset

help:
	@echo "make up             — start infrastructure stack"
	@echo "make down           — stop stack (keep volumes)"
	@echo "make reset          — stop stack + remove volumes (DESTRUCTIVE)"
	@echo "make logs           — follow logs"
	@echo "make ps             — list services"
	@echo "make pull-model     — download Qwen2.5-VL-7B-AWQ into ./models (needs internet)"
	@echo "make init-neo4j     — apply Neo4j constraints manually"

up:
	docker compose up -d

down:
	docker compose down

reset:
	docker compose down -v
	rm -rf ./models/Qwen2.5-VL-7B-Instruct-AWQ

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

# Run ONCE on a machine WITH internet, then copy ./models to the air-gapped host
pull-model:
	huggingface-cli download Qwen/Qwen2.5-VL-7B-Instruct-AWQ \
		--local-dir ./models/Qwen2.5-VL-7B-Instruct-AWQ

init-neo4j:
	docker compose run --rm neo4j-init
