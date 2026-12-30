from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or .env."""

    database_url: str
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "qwen2.5:3b"
    ollama_embed_model: str = "nomic-embed-text"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    ai_default_model: str = ""
    ai_advanced_model: str = ""
    ai_max_output_tokens: int = 1200
    ai_request_timeout: int = 60
    embed_dim: int = 768
    top_k: int = 4
    max_upload_mb: int = 15

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


cfg = Settings()
