"""Configuration.

Where things come from, in order of priority:
  1. what the person chose in the app (Access & settings): stored in the local database, and the AI key in
     Windows Credential Manager (never in a plain file)
  2. environment variables / a .env file (for developers)
  3. sensible defaults

When packaged as lunitiAI.exe, data lives in %LOCALAPPDATA%\\lunitiAI (each Windows user has their own),
and the built interface is read from inside the package.
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(__file__).resolve().parent.parent                       # the source folder (development)
RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", ROOT))               # where the built UI is bundled
INSTALL_ROOT = Path(sys.executable).resolve().parent if FROZEN else ROOT


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def data_dir() -> Path:
    custom = _env("LUNITI_DB_PATH")
    if custom:
        return Path(custom).parent
    if FROZEN:
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "lunitiAI"
    return ROOT / "data"


def db_path() -> Path:
    custom = _env("LUNITI_DB_PATH")
    return Path(custom) if custom else data_dir() / "lunitiai.db"


load_dotenv(data_dir() / ".env" if FROZEN else ROOT / ".env")


def _setting(key: str) -> str | None:
    """A value the person saved in the app, if any (imported lazily: db imports this module)."""
    try:
        from . import db
        if not db_path().exists():
            return None
        return db.get_setting(key)
    except Exception:
        return None


def ai_provider_name() -> str:
    return _setting("ai_provider_name") or _env("LUNITI_AI_PROVIDER_NAME", "FreeLLMAPI")


def ai_base_url() -> str:
    return (_setting("ai_base_url") or _env("LUNITI_AI_BASE_URL", "http://127.0.0.1:31415/v1")).rstrip("/")


def ai_api_key() -> str:
    from . import secrets_store
    return secrets_store.get("ai_api_key") or _env("LUNITI_AI_API_KEY")


def ai_default_model() -> str:
    return _env("LUNITI_AI_DEFAULT_MODEL", "auto:reliable")


def ai_timeout_seconds() -> float:
    try:
        return float(_env("LUNITI_AI_TIMEOUT_SECONDS", "90"))
    except ValueError:
        return 90.0
