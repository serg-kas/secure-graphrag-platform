"""Pytest configuration: env defaults so tests don't depend on shell exports.

Loaded by pytest BEFORE any test module (and before `api.main` is imported).
If a real env var is already set, `setdefault` keeps it; otherwise uses test defaults.
"""

from __future__ import annotations

import os

# Test-only JWT secret (never used in production).
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-0123456789abcdef")

# Some tests construct Settings() at import time (api/main.py). Disable
# HTTP calls to embedding / vLLM during unit tests by pointing at closed ports.
os.environ.setdefault("EMBEDDING_URL", "http://127.0.0.1:1")
os.environ.setdefault("VLLM_URL", "http://127.0.0.1:1")
