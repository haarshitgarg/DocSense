from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-4-6"

    ollama_host: str = "http://localhost:11434"
    embed_model: str = "nomic-embed-text"

    chroma_host: str = "localhost"
    chroma_port: int = 8001

    backend_port: int = 8000


settings = Settings()
