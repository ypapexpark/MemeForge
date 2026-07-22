from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_mode: Literal["personal_free", "commercial_credits"] = "personal_free"
    app_access_token: str = ""
    app_name: str = "MemeForge"
    app_tagline: str = "High-fidelity photo & video studio"
    host: str = "127.0.0.1"
    port: int = 8790

    # False = free open service (no token). True = private token gate.
    require_access_token: bool = False

    max_upload_mb: int = 80
    max_video_seconds: int = 60
    max_concurrent_jobs: int = 1
    rate_limit_per_minute: int = 30

    # Face identity: auto | insightface | opencv
    face_swap_engine: str = "auto"
    # Default social export: instagram | tiktok | youtube_shorts | youtube
    face_swap_quality: str = "instagram"

    # Local Mac DX: loopback-only token auto-fill (only when require_access_token=true)
    allow_local_bootstrap: bool = True

    openai_api_key: str = ""
    openai_image_model: str = "gpt-image-1"
    image_gen_provider: str = "openai"

    data_dir: str = "data"

    @property
    def is_loopback_bind(self) -> bool:
        h = (self.host or "").strip().lower()
        return h in {"127.0.0.1", "localhost", "::1"}

    @property
    def local_bootstrap_enabled(self) -> bool:
        # Only meaningful when tokens are required; open free mode never exposes tokens.
        return bool(
            self.require_access_token
            and self.allow_local_bootstrap
            and self.is_loopback_bind
            and self.app_mode == "personal_free"
        )

    @property
    def is_open_free(self) -> bool:
        """Anyone can use the API without a token (rate-limited by IP)."""
        return not self.require_access_token

    @property
    def root(self) -> Path:
        return ROOT

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        if not p.is_absolute():
            p = ROOT / p
        return p

    @property
    def uploads_path(self) -> Path:
        return self.data_path / "uploads"

    @property
    def outputs_path(self) -> Path:
        return self.data_path / "outputs"

    @property
    def db_path(self) -> Path:
        return self.data_path / "jobs.db"

    @property
    def models_path(self) -> Path:
        return self.data_path / "models"

    @property
    def fixtures_path(self) -> Path:
        return self.data_path / "fixtures"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def image_gen_enabled(self) -> bool:
        return bool(self.openai_api_key.strip())

    def ensure_dirs(self) -> None:
        self.uploads_path.mkdir(parents=True, exist_ok=True)
        self.outputs_path.mkdir(parents=True, exist_ok=True)
        self.models_path.mkdir(parents=True, exist_ok=True)
        self.fixtures_path.mkdir(parents=True, exist_ok=True)
        self.data_path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.app_access_token:
        # Dev fallback: stable-enough token printed once at boot if missing.
        # Prefer setting APP_ACCESS_TOKEN in .env for real use.
        s.app_access_token = secrets.token_urlsafe(24)
    s.ensure_dirs()
    return s
