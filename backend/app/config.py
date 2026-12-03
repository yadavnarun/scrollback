import os
from functools import lru_cache
from pathlib import Path


def local_timezone() -> str:
    """IANA name of this machine's timezone (e.g. Asia/Kolkata), used for day/month grouping."""
    if os.environ.get("TZ") and "/" in os.environ["TZ"]:
        return os.environ["TZ"]
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return "UTC"

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://reel:reel@localhost:5433/reel"
    data_dir: Path = Path("data")
    app_token: str = "change-me"
    session_secret: str = "change-me-too"
    cookie_secure: bool = True

    # AI provider (see docs/providers.md): claude-cli | codex-cli | antigravity-cli | gemini-cli | copilot-cli | api
    # | any installed plugin. Model per task: AI_MODEL_<TASK>, else AI_MODEL, else the provider's default.
    ai_provider: str = "claude-cli"
    ai_model: str | None = None
    ai_model_pipeline: str | None = None
    ai_model_ask: str | None = None
    ai_model_fast: str | None = None
    ai_timeout_s: int | None = None  # falls back to claude_timeout_s
    ai_api_base: str | None = None  # api provider: custom endpoint (e.g. a remote Ollama / OpenAI-compatible server)
    codex_bin: str = "codex"
    agy_bin: str = "agy"
    gemini_bin: str = "gemini"
    copilot_bin: str = "copilot"

    # claude-cli (CLAUDE_MODEL_* still work; AI_MODEL_* win when both are set)
    claude_bin: str = "claude"
    claude_model_pipeline: str = "sonnet"
    claude_model_ask: str = "sonnet"
    claude_model_fast: str = "haiku"
    claude_timeout_s: int = 300

    whisper_model: str = "mlx-community/whisper-large-v3-turbo"
    ocr_languages: list[str] = ["en", "hi"]
    max_keyframes: int = 10
    model_cache_dir: Path = Path(__file__).resolve().parents[2] / "data" / "models"
    frontend_dist: Path = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    long_video_s: int = 900
    timezone: str = local_timezone()
    search_max_distance: float = 0.3  # loose cosine backstop; the reranker decides relevance
    related_max_distance: float = 0.2  # e5 item-to-item: related items measured at ≤0.2, unrelated 0.21+
    connect_max_distance: float = 0.21
    embed_model: str = "intfloat/multilingual-e5-large"
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    # Relevance floor for meaning-only search matches (keyword matches always count); see app.search._weak_meaning_matches
    rerank_min_score: float = -7.0       # absolute floor
    rerank_relative_gap: float = 3.0     # … and no more than this below the best meaning match
    rerank_keyword_floor: float = -3.0   # … and at least this when the query also matched items by keyword


@lru_cache
def get_settings() -> Settings:
    return Settings()
