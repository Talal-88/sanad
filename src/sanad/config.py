"""Application settings, read from environment variables and an optional .env file.

Every setting can be overridden with an environment variable prefixed ``SANAD_``,
for example ``SANAD_LLM_MODEL=qwen3:1.7b``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
SearchMethod = Literal["dense", "sparse", "bm25"]


class Settings(BaseSettings):
    """All runtime configuration for Sanad."""

    model_config = SettingsConfigDict(
        env_prefix="SANAD_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Storage
    data_dir: Path = Field(default=Path("data"), description="Root folder for local data.")
    sources_file: Path = Field(
        default=Path("sources.yaml"), description="List of documents to download and index."
    )
    web_dir: Path = Field(
        default=Path("web/dist"), description="Built web app that `sanad serve` hosts."
    )

    # Retrieval
    embedding_model: str = Field(default="BAAI/bge-m3", description="Hugging Face model id.")
    top_k: int = Field(default=8, ge=1, le=50, description="Passages passed to the LLM.")
    search_methods: list[SearchMethod] = Field(
        default=["dense"],
        min_length=1,
        description="Rankings fused by RRF. Lexical methods hurt cross-lingual queries.",
    )

    # Generation
    ollama_url: HttpUrl = Field(default=HttpUrl("http://localhost:11434"))
    llm_model: str = Field(default="qwen3:4b-instruct", description="Ollama model tag.")
    llm_think: bool | None = Field(
        default=None,
        description="Turn the model's reasoning on or off. Unset leaves it to the model; set it "
        "only for models that can switch, such as qwen3:1.7b.",
    )
    llm_context: int = Field(
        default=8192,
        ge=2048,
        le=131072,
        description="Context window in tokens. Ollama silently cuts prompts that do not fit.",
    )
    llm_max_tokens: int = Field(
        default=2048, ge=64, le=32768, description="Most tokens per reply, thinking included."
    )

    log_level: LogLevel = "INFO"

    @property
    def raw_dir(self) -> Path:
        """Downloaded source documents."""
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        """Extracted text and chunks."""
        return self.data_dir / "processed"

    @property
    def index_dir(self) -> Path:
        """Vector and keyword indexes."""
        return self.data_dir / "index"


@lru_cache
def get_settings() -> Settings:
    """Return the settings, loaded once per process."""
    return Settings()
