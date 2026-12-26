"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # App
    app_name: str = "CodeTrace"
    app_env: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
    data_dir: str = str(PROJECT_ROOT / "data")
    log_level: str = "INFO"

    # Security & ingestion limits
    max_upload_size_mb: int = Field(default=50, ge=1, le=500)
    max_extracted_size_mb: int = Field(default=200, ge=1, le=2000)
    max_file_size_kb: int = Field(default=512, ge=16, le=4096)
    max_files_per_repo: int = Field(default=3000, ge=10, le=20000)
    rate_limit_per_minute: int = Field(default=120, ge=10, le=5000)
    enable_session_isolation: bool = True

    # LLM provider
    llm_provider: str = "gemini"  # gemini | openai_compatible | none
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    # Includes the first request. Only transient server errors are retried.
    gemini_retry_attempts: int = Field(default=3, ge=1, le=5)
    # Optional: another generation model available to your existing API key.
    gemini_fallback_model: str = ""

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"

    # Embedding provider
    embedding_provider: str = "auto"  # auto | fastembed | huggingface | gemini | tfidf
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    hf_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    gemini_embedding_model: str = "text-embedding-004"
    embedding_batch_size: int = Field(default=64, ge=1, le=512)

    # Vector store (Qdrant)
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    qdrant_collection_prefix: str = "codetrace"

    # Knowledge graph (Neo4j)
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "codetrace_password"
    neo4j_database: str = "neo4j"
    neo4j_enabled: bool = True

    # Retrieval & reranking
    top_k_vector: int = Field(default=25, ge=1, le=100)
    top_k_bm25: int = Field(default=25, ge=1, le=100)
    top_k_final: int = Field(default=8, ge=1, le=40)
    rrf_k: int = Field(default=60, ge=1, le=200)
    enable_reranking: bool = True
    reranker_provider: str = "auto"  # auto | cross_encoder | heuristic
    cross_encoder_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # GitHub integration (optional)
    github_token: str = ""
    github_request_timeout: int = Field(default=20, ge=5, le=120)

    # Evaluation
    enable_ragas: bool = True

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        return p

    @property
    def repos_dir(self) -> Path:
        return self.data_path / "repositories"

    @property
    def qdrant_dir(self) -> Path:
        return self.data_path / "qdrant"

    @property
    def sqlite_path(self) -> Path:
        return self.data_path / "codetrace.db"

    def ensure_dirs(self) -> None:
        self.data_path.mkdir(parents=True, exist_ok=True)
        self.repos_dir.mkdir(parents=True, exist_ok=True)
        self.qdrant_dir.mkdir(parents=True, exist_ok=True)

    @property
    def llm_configured(self) -> bool:
        if self.llm_provider == "gemini":
            return bool(self.gemini_api_key.strip())
        if self.llm_provider == "openai_compatible":
            return bool(self.openai_api_key.strip() and self.openai_base_url.strip())
        return False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
