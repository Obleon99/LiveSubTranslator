import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _get(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _get_int(name: str, default: int) -> int:
    value = _get(name, "")
    return int(value) if value else default


ANTHROPIC_API_KEY = _get("ANTHROPIC_API_KEY")
TRANSLATION_MODEL = _get("TRANSLATION_MODEL", "claude-haiku-4-5-20251001")

WHISPER_MODEL_SIZE = _get("WHISPER_MODEL_SIZE", "small")
WHISPER_DEVICE = _get("WHISPER_DEVICE", "cpu")
TARGET_LANGUAGE = _get("TARGET_LANGUAGE", "it")

AZURE_CLIENT_ID = _get("AZURE_CLIENT_ID")
AZURE_TENANT_ID = _get("AZURE_TENANT_ID", "consumers")
ONENOTE_SECTION_ID = _get("ONENOTE_SECTION_ID")
ONENOTE_PAGE_TITLE = _get("ONENOTE_PAGE_TITLE", "Live Subtitles")
ONENOTE_FLUSH_SECONDS = _get_int("ONENOTE_FLUSH_SECONDS", 8)

AUDIO_DEVICE_NAME = _get("AUDIO_DEVICE_NAME")

TOKEN_CACHE_PATH = BASE_DIR / "token_cache.bin"

GRAPH_AUTHORITY = f"https://login.microsoftonline.com/{AZURE_TENANT_ID}"
GRAPH_SCOPES = ["Notes.ReadWrite"]


def validate_for_pipeline() -> list[str]:
    """Ritorna una lista di problemi di configurazione bloccanti per l'avvio della pipeline completa."""
    problems = []
    if not ANTHROPIC_API_KEY:
        problems.append("ANTHROPIC_API_KEY mancante in .env")
    if not AZURE_CLIENT_ID:
        problems.append("AZURE_CLIENT_ID mancante in .env (vedi README.md per la registrazione app Azure)")
    return problems
