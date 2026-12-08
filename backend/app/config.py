from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Agentic Invoice Capture"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/invoice_db"
    db_schema: Optional[str] = "invoice_capture"

    storage_backend: Literal["local", "s3"] = "local"
    local_storage_dir: Path = Path("./data/uploads")
    aws_s3_bucket: Optional[str] = None
    aws_region: Optional[str] = None

    llm_provider: Literal["gemini", "openai"] = "gemini"
    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_api_key: Optional[str] = None
    openai_model: str = "gpt-4o-mini"

    max_extraction_retries: int = 2
    math_tolerance: float = 1.0
    require_customer_po: bool = False

    def has_llm_credentials(self) -> bool:
        if self.llm_provider == "gemini":
            return bool(self.gemini_api_key and self.gemini_api_key.strip())
        if self.llm_provider == "openai":
            return bool(self.openai_api_key and self.openai_api_key.strip())
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()
