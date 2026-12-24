"""Typed settings. Override any of them with a WEALTHLENS_ environment variable."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WEALTHLENS_", env_file=REPO_ROOT / ".env", extra="ignore", populate_by_name=True
    )

    data_dir: Path = REPO_ROOT / "data"
    uploads_enabled: bool = True  # off on a public site, so no one sends a real statement
    results_dir: Path | None = None  # set only in the deployment image
    max_upload_bytes: int = 20 * 1024 * 1024
    cors_origins: list[str] = ["http://localhost:3000"]

    # Only the chat uses these. The key comes from GEMINI_API_KEY.
    gemini_api_key: SecretStr = Field(SecretStr(""), validation_alias="GEMINI_API_KEY")
    # Tried in order, fastest first: free models are often overloaded.
    agent_models: tuple[str, ...] = ("gemini-3.5-flash-lite", "gemini-3.6-flash")

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def demo_dir(self) -> Path:
        return self.data_dir / "demo"

    @property
    def evaluation_path(self) -> Path:
        return self.data_dir / "eval" / "agent.json"

    @property
    def comparison_path(self) -> Path:
        return self.data_dir / "eval" / "team.json"

    @property
    def review_dir(self) -> Path:
        return self.data_dir / "review"

    @property
    def watch_dir(self) -> Path:
        return self.data_dir / "watch"

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "runtime" / "audit.db"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "runtime" / "wealthlens.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
