"""Application settings.

All configuration comes from environment variables (or a .env file),
so no secret is ever written in the code.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings. Each field name maps to an UPPER_CASE env variable."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- General ---
    app_name: str = "Podcast Research Agent"
    environment: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # --- Database ---
    # Async driver for FastAPI, sync driver for the Celery worker.
    database_url: str = "postgresql+asyncpg://podcast:podcast@localhost:5432/podcast_agent"
    sync_database_url: str = "postgresql+psycopg://podcast:podcast@localhost:5432/podcast_agent"

    # --- Redis / Celery ---
    redis_url: str = "redis://localhost:6379/0"
    celery_task_always_eager: bool = False # True runs tasks inline (tests only)

    # --- OpenAI ---
    openai_api_key: SecretStr | None = None
    llm_model: str = "gpt-4o"                 # answers, final summaries, agent
    llm_small_model: str = "gpt-4o-mini"      # map steps, judging
    embedding_model: str = "text-embedding-3-small"
    transcription_model: str = "whisper-1"    # must support verbose_json segments
    openai_timeout_seconds: float = 120.0
    openai_max_retries: int = 3

    # --- Ingestion ---
    upload_dir: str = "./uploads"
    max_upload_mb: int = 200
    max_podcast_minutes: int = 180
    caption_languages: str = "en,en-US,en-GB"

    # --- RAG ---
    chunk_target_seconds: int = 75
    retrieval_top_k: int = 5
    retrieval_candidates: int = 30
    rrf_k: int = 60

    # --- Email (Mailpit in development) ---
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = False
    email_from: str = "Podcast Research Agent <agent@localhost>"

    # --- Agent ---
    agent_recursion_limit: int = 25

    # --- Evaluation ---
    evaluation_dataset_path: str = "app/evaluation/dataset.json"

    @property
    def cors_origin_list(self) -> list[str]:
        """Turn 'a,b,c' into ['a', 'b', 'c']."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def caption_language_list(self) -> list[str]:
        return [lang.strip() for lang in self.caption_languages.split(",") if lang.strip()]

    @property
    def checkpoint_conninfo(self) -> str:
        """Plain PostgreSQL URL (no '+psycopg') for LangGraph's checkpointer."""
        return self.sync_database_url.replace("postgresql+psycopg://", "postgresql://")

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    """Create Settings once and reuse it everywhere (cached)."""
    return Settings()