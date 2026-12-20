"""Server-side configuration loaded exclusively from environment variables."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - fallback when running standalone without python-dotenv
    def load_dotenv(path: Path) -> bool:
        if not path.exists():
            return False
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
        return True

# Load .env if present (Docker injects env vars directly; .env is useful for local dev)
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    port: int
    db_path: Path
    admin_password: str
    admin_password_hash: str
    session_secret: str
    session_ttl_seconds: int
    cookie_secure_mode: str  # "auto" | "true" | "false"
    ollama_base_url: str
    ollama_model: str
    ollama_timeout_seconds: float
    n8n_webhook_url: str
    n8n_api_key: str
    n8n_timeout_seconds: float


def load_settings() -> Settings:
    db_path_raw = os.getenv("DB_PATH", str(BASE_DIR / "data" / "scenaria.db"))
    session_secret = os.getenv("SESSION_SECRET", "").strip()
    if not session_secret:
        # Ephemeral fallback so app never boots with a hardcoded weak secret
        session_secret = secrets.token_hex(32)

    return Settings(
        port=int(os.getenv("PORT", "3080")),
        db_path=Path(db_path_raw),
        admin_password=os.getenv("ADMIN_PASSWORD", ""),
        admin_password_hash=os.getenv("ADMIN_PASSWORD_HASH", "").strip(),
        session_secret=session_secret,
        session_ttl_seconds=int(os.getenv("SESSION_TTL_SECONDS", str(60 * 60 * 24 * 14))),
        cookie_secure_mode=os.getenv("COOKIE_SECURE", "auto").strip().lower(),
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://ollama:11434").rstrip("/"),
        ollama_model=os.getenv(
            "OLLAMA_MODEL",
            "hf.co/HauhauCS/Gemma-4-E2B-Uncensored-HauhauCS-Aggressive:Q6_K_P",
        ).strip(),
        ollama_timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180")),
        n8n_webhook_url=os.getenv("N8N_WEBHOOK_URL", "").strip(),
        n8n_api_key=os.getenv("N8N_API_KEY", "").strip(),
        n8n_timeout_seconds=float(os.getenv("N8N_TIMEOUT_SECONDS", "30")),
    )


settings = load_settings()
