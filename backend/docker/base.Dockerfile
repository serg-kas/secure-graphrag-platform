# Base image for all backend services (api, orchestrator, guardrails, ingestion).
# Each service Dockerfile starts with:
#   FROM sgrag-backend-base:latest
# and only adds its own CMD.

FROM python:3.11-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# System deps: build tools for psycopg/presidio, curl for healthchecks
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        curl \
        && rm -rf /var/lib/apt/lists/*

# Install deps first (layer caching)
COPY pyproject.toml ./
RUN pip install --upgrade pip \
    && pip install -e "." \
    && pip install ".[dev]" || true

COPY shared/ ./shared/
COPY rbac/ ./rbac/
COPY ingestion/ ./ingestion/
COPY guardrails/ ./guardrails/
COPY orchestrator/ ./orchestrator/
COPY api/ ./api/
COPY frontend/ ./frontend/

# Default: just show python; each service sets its own CMD
CMD ["python", "-c", "print('sgrag-backend-base')"]