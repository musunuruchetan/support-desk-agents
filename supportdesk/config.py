"""Settings, read once from environment variables."""

import os
from dataclasses import dataclass, field
from pathlib import Path

POLICY_DIR = Path(__file__).resolve().parent.parent / "policies"


def _env(name: str, default: str) -> str:
    # Docker Compose passes unset variables through as empty strings.
    return os.environ.get(name) or default


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: _env(
            "DATABASE_URL", "postgresql://support:support@localhost:5432/support"
        )
    )
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL", "redis://localhost:6379/0"))
    chroma_host: str = field(default_factory=lambda: _env("CHROMA_HOST", "localhost"))
    chroma_port: int = field(default_factory=lambda: int(_env("CHROMA_PORT", "8000")))
    # "minilm" is a small model that runs locally. "hash" matches words only and is for tests.
    embeddings: str = field(default_factory=lambda: _env("EMBEDDINGS", "minilm"))
    ollama_base_url: str = field(
        default_factory=lambda: _env("OLLAMA_BASE_URL", "http://localhost:11434")
    )

    # Business rules. They live in code, so no prompt can talk an agent out of them.
    refund_window_days: int = 30
    auto_refund_limit_cents: int = 50_00
    auto_refund_period_days: int = 30

    # An agent that has not finished after this many model calls hands over to a person.
    max_supervisor_steps: int = 8
    max_specialist_steps: int = 6


settings = Settings()
