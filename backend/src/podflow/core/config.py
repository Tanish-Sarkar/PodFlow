from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Application configuration via environment variables.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: SecretStr = SecretStr("postgresql+psycopg://podflow_app@localhost:5432/podflow")

    @field_validator("database_url", mode="before")
    @classmethod
    def validate_database_url(cls, v: str | SecretStr | None) -> SecretStr:
        if not v or not str(v).strip():
            return SecretStr("postgresql+psycopg://podflow_app@localhost:5432/podflow")
        return v if isinstance(v, SecretStr) else SecretStr(str(v).strip())

    @property
    def database_dsn(self) -> str:
        return self.database_url.get_secret_value()

    # Supabase
    supabase_url: str | None = None
    supabase_anon_key: SecretStr | None = None
    supabase_publishable_key: SecretStr | None = None
    supabase_jwks_url: str | None = None

    # Google / OAuth
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None

    # AI
    ai_backend: Literal["cloud", "ollama"] = "cloud"
    ollama_port: int = Field(default=11434, ge=1, le=65535)
    ollama_model_id: str = Field(default="qwen3:1.7b", min_length=1, max_length=200)
    ollama_context_tokens: int = Field(default=4096, ge=2048, le=32768)
    ollama_embedding_model_id: str = Field(default="nomic-embed-text", min_length=1, max_length=200)
    ollama_embedding_dimensions: int = Field(default=768, ge=128, le=3072)
    gemini_api_key: SecretStr | None = None
    gemini_embedding_model_id: str = Field(
        default="gemini-embedding-001", min_length=1, max_length=100
    )
    gemini_embedding_dimensions: int = Field(default=768, ge=128, le=3072)
    groq_api_key: SecretStr | None = None
    knowledge_model_id: str = Field(default="openai/gpt-oss-20b", min_length=1, max_length=200)
    knowledge_generation_timeout_seconds: int = Field(default=50, ge=10, le=120)
    chat_evidence_threshold: float = Field(default=0.7, ge=0, le=1)
    chat_judge_backend: Literal["same", "lmstudio"] = "same"
    chat_judge_model_id: str = Field(default="podflow-phi-judge", min_length=1, max_length=200)
    chat_judge_port: int = Field(default=1234, ge=1, le=65535)
    gotenberg_url: str = "http://127.0.0.1:3101"
    searxng_url: str | None = None
    searxng_username: str | None = None
    searxng_password: SecretStr | None = None


def get_settings() -> Settings:
    """
    Return the application settings.
    """
    return Settings()


class AlembicSettings(BaseSettings):
    """Migration-only configuration. Never instantiate from FastAPI runtime code."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    admin_database_url: SecretStr = Field(validation_alias="ALEMBIC_DATABASE_URL")

    @property
    def database_dsn(self) -> str:
        return self.admin_database_url.get_secret_value()


def get_alembic_settings() -> AlembicSettings:
    """Read admin credentials only in the migration environment."""
    return AlembicSettings()
