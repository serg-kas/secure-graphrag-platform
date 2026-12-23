"""Application settings loaded from environment (.env)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All backend settings in one place.

    Defaults target the local dev setup (services on localhost).
    Inside Docker Compose, override via env (qdrant:6333, neo4j:7687, ...).
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Data Plane: Qdrant ---
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "chunks"
    qdrant_vector_size: int = 1024          # bge-m3 dense

    # --- Data Plane: Neo4j ---
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = ""

    # --- Data Plane: PostgreSQL ---
    postgres_dsn: str = "postgresql://sgrag:sgrag@localhost:5432/sgrag"

    # --- Data Plane: vLLM (OpenAI-compatible) ---
    vllm_url: str = "http://localhost:8000"
    vllm_model: str = "qwen2.5-vl-7b"
    vllm_timeout_s: float = 120.0

    # --- Data Plane: Embedding / Reranker (in-process or sidecar, set later) ---
    embedding_url: str = "http://localhost:8004"
    reranker_url: str = "http://localhost:8005"

    # --- Observability ---
    otel_exporter_otlp_endpoint: str = "http://localhost:4317"
    otel_service_name: str = "sgrag-backend"
    log_level: str = "INFO"

    # --- Security ---
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_ttl_seconds: int = 3600

    # --- Orchestrator ---
    agent_max_iterations: int = 5
    agent_retrieval_top_k: int = 20
    agent_rerank_top_n: int = 8
    agent_graph_max_hops: int = 2


@lru_cache
def get_settings() -> Settings:
    """Singleton settings. Cached so env is parsed once."""
    return Settings()
