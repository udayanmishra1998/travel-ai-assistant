from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "qwen3.5:4b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout_seconds: float = 120

    data_dir: Path = BACKEND_DIR / "../data"
    db_path: Path = BACKEND_DIR / "storage/app.db"
    vector_dir: Path = BACKEND_DIR / "storage/vectors"

    frontend_origin: str = "http://localhost:5173"

    # Conversation memory: how many stored messages the model sees each turn.
    history_messages: int = 20

    # Web search fallback (free, no API key: DuckDuckGo).
    web_search_enabled: bool = True
    web_search_max_results: int = 4
    web_search_region: str = "in-en"
    web_search_backends: str = "duckduckgo,yahoo,brave,startpage,mojeek"  # free engines, tried in order
    tavily_api_key: str = ""  # optional: free tier at tavily.com; used first when set (more reliable)


@lru_cache
def get_settings() -> Settings:
    return Settings()
