from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # The repo-root .env is read when running from backend/; a backend/.env, if present, wins.
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql+psycopg://coordo:coordo@localhost:5432/coordo"
    redis_url: str = "redis://localhost:6379/0"
    storage_dir: str = "./storage_data"
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    # Folder holding the exported project data the assistant explains (project.json, else
    # sample.json). Empty means frontend/src/data in this repository.
    ai_project_data_dir: str = ""

    # The primary provider, then a comma-separated list of fallbacks tried in order when the
    # primary is unavailable. Set LLM_FALLBACK_PROVIDERS to an empty string to disable fallback.
    llm_provider: str = "anthropic"
    llm_fallback_providers: str = "ollama"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: str = "medium"
    # "default" lets Anthropic re-run a safety-declined request on its recommended model.
    # Set to an empty string for models that do not support server-side fallback.
    anthropic_refusal_fallback: str = "default"
    anthropic_timeout_seconds: float = 120.0
    anthropic_max_retries: int = 2

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:4b"
    ollama_timeout_seconds: float = 300.0
    ollama_disable_thinking: bool = True
    # Ollama's default context window is a few thousand tokens and silently truncates longer
    # prompts. The assistant sends a whole project's findings, about 10k to 15k tokens.
    ollama_num_ctx: int = 32768

    # How the drawing reader gives each label to a member: "rule" (the nearest member within
    # 20 points) or "model" (the trained label matcher; needs the ml extra). Labels the model is
    # not confident about are left unmatched and reported for review.
    label_matcher: str = "rule"
    # Empty means the frozen model in research/label_matching/models/.
    label_model_path: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
