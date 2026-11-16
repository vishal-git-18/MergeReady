from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App configuration, read from environment variables or a .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    github_app_id: int
    github_app_private_key_path: Path
    poll_interval_seconds: int = Field(default=60, ge=1)
    log_level: str = "INFO"

    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3307
    mysql_database: str = "mergeready"
    mysql_user: str = "mergeready_admin"
    mysql_password: str


def load_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
