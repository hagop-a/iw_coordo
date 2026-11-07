from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://coordo:coordo@localhost:5432/coordo"
    redis_url: str = "redis://localhost:6379/0"
    storage_dir: str = "./storage_data"
    cors_origins: list[str] = ["http://localhost:3000"]

    llm_provider: str = "anthropic"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"


@lru_cache
def get_settings() -> Settings:
    return Settings()
