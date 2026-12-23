"""Typed settings. Override any of them with a WEALTHLENS_ environment variable."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WEALTHLENS_")

    data_dir: Path = REPO_ROOT / "data"
    max_upload_bytes: int = 20 * 1024 * 1024
    cors_origins: list[str] = ["http://localhost:3000"]

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def demo_dir(self) -> Path:
        return self.data_dir / "demo"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "runtime" / "wealthlens.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
