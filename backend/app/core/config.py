"""Application settings, loaded from environment variables or a .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "LogiSEAL"
    environment: str = "development"
    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'exportsathi.db').as_posix()}"
    storage_dir: Path = BASE_DIR / "data" / "files"
    cors_origins: str = ""  # other sites allowed to call the API, comma separated; empty = only the app's own pages
    api_key: str = ""  # when set, every /api request must send X-API-Key

    # Optional LLM. "none" keeps everything offline (rules + OCR).
    llm_provider: str = "none"  # none | gemini | groq | ollama
    llm_api_key: str = ""
    llm_model: str = ""  # defaults per provider when empty
    ollama_url: str = "http://localhost:11434"
    llm_timeout: float = 45.0

    max_upload_mb: int = 25
    ocr_enabled: bool = True
    live_checks: bool = True  # read ICEGATE exchange rates and the DGFT list at start and every few hours


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    (BASE_DIR / "data").mkdir(parents=True, exist_ok=True)
    return s
