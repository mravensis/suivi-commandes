"""Configuration par variables d'environnement (voir .env.example). Aucune clé dans l'APK."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./autodiag.db")
    redis_url: str = os.getenv("REDIS_URL", "")
    storage_dir: str = os.getenv("STORAGE_DIR", "./storage")
    api_tokens: tuple[str, ...] = tuple(t.strip() for t in os.getenv("API_TOKENS", "").split(",") if t.strip())
    rate_limit_per_min: int = int(os.getenv("RATE_LIMIT_PER_MIN", "120"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "25"))
    monthly_budget_usd: float = float(os.getenv("MONTHLY_AI_BUDGET_USD", "50"))
    allow_insecure_dev: bool = os.getenv("ALLOW_INSECURE_DEV", "0") == "1"


settings = Settings()
