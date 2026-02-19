import os
from dataclasses import dataclass
from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    bot_token: str
    db_path: str
    files_dir: str
    download_files: bool
    sources_dir: str
    embeddings_dir: str
    embeddings_model: str
    silent_mode: bool
    mini_app_url: str
    ollama_timeout_s: float
    ollama_base_url: str
    ollama_model: str


def load_settings() -> Settings:
    load_dotenv()
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN is required. Set it in .env")

    db_path = os.getenv(
        "DB_PATH",
        os.path.abspath(os.path.join(os.getcwd(), "data", "bot.db")),
    )
    files_dir = os.getenv(
        "FILES_DIR",
        os.path.abspath(os.path.join(os.getcwd(), "data", "files")),
    )
    download_files = os.getenv("DOWNLOAD_FILES", "0").strip() == "1"
    sources_dir = os.getenv(
        "SOURCES_DIR",
        os.path.abspath(os.path.join(os.getcwd(), "data", "sources")),
    )
    embeddings_dir = os.getenv(
        "EMBEDDINGS_DIR",
        os.path.abspath(os.path.join(os.getcwd(), "data", "embeddings")),
    )
    embeddings_model = os.getenv("EMBEDDINGS_MODEL", "all-MiniLM-L6-v2").strip()
    silent_mode = os.getenv("SILENT_MODE", "0").strip() == "1"
    mini_app_url = os.getenv("MINI_APP_URL", "").strip()
    ollama_timeout_s = float(os.getenv("OLLAMA_TIMEOUT_S", "120"))
    ollama_base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
    ollama_model = os.getenv("OLLAMA_MODEL", "llama3.1:8b").strip()

    return Settings(
        bot_token=bot_token,
        db_path=db_path,
        files_dir=files_dir,
        download_files=download_files,
        sources_dir=sources_dir,
        embeddings_dir=embeddings_dir,
        embeddings_model=embeddings_model,
        silent_mode=silent_mode,
        mini_app_url=mini_app_url,
        ollama_timeout_s=ollama_timeout_s,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
    )
