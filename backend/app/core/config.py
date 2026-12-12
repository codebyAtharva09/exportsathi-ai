"""Application settings, loaded from environment variables or a .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ExportSathi AI"
    environment: str = "development"
    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'exportsathi.db').as_posix()}"
    storage_dir: Path = BASE_DIR / "data" / "files"
    cors_origins: str = "*"
    api_key: str = ""  # when set, every /api request must send X-API-Key

    # Optional LLM. "none" keeps everything offline (rules + OCR).
    llm_provider: str = "none"  # none | gemini | groq | ollama
    llm_api_key: str = ""
    llm_model: str = ""  # defaults per provider when empty
    ollama_url: str = "http://localhost:11434"
    llm_timeout: float = 45.0

    # XportPRO integration. "sandbox" uses the built-in mock so the full flow works offline.
    xportpro_mode: str = "sandbox"  # sandbox | live | off
    xportpro_base_url: str = ""  # e.g. https://xportpro.softlinkglobal.com
    xportpro_api_key: str = ""
    xportpro_webhook_secret: str = ""  # shared secret XportPRO sends in X-XportPRO-Signature (HMAC-SHA256)
    public_base_url: str = "http://localhost:8000"

    max_upload_mb: int = 25
    ocr_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    (BASE_DIR / "data").mkdir(parents=True, exist_ok=True)
    return s
