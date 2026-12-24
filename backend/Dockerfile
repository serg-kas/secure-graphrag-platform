# Multi-stage Dockerfile for secure-graphrag-platform backend services.
#
# Targets:
#   - base     : shared Python env with all deps + code
#   - api      : FastAPI Gateway (uvicorn :8080)
#   - frontend : Streamlit UI (:8501)
#
# Build:
#   docker compose -f infra/docker-compose.yml build api frontend

FROM python:3.11-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app

WORKDIR /app

# System deps: build tools for psycopg/presidio, curl for healthchecks
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        curl \
        && rm -rf /var/lib/apt/lists/*

# Copy code first (needed for editable install and package discovery)
COPY pyproject.toml ./
COPY shared/ ./shared/
COPY rbac/ ./rbac/
COPY ingestion/ ./ingestion/
COPY guardrails/ ./guardrails/
COPY orchestrator/ ./orchestrator/
COPY api/ ./api/
COPY frontend/ ./frontend/

# Install package (editable — code is already in /app) + deps.
# NOTE: for production, switch to `pip install .` (non-editable) and drop [dev].
RUN pip install --upgrade pip \
    && pip install -e "."

# Default: just print; services override CMD
CMD ["python", "-c", "print('sgrag-backend-base')"]


# --- API Gateway -------------------------------------------------------------
FROM base AS api

EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD curl -fsS http://localhost:8080/healthz || exit 1

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8080"]


# --- Frontend (Streamlit) ----------------------------------------------------
FROM base AS frontend

EXPOSE 8501

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD curl -fsS http://localhost:8501/_stcore/health || exit 1

CMD ["streamlit", "run", "frontend/app.py", \
     "--server.port", "8501", \
     "--server.address", "0.0.0.0", \
     "--server.headless", "true", \
     "--browser.gatherUsageStats", "false"]