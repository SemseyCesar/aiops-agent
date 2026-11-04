"""Validated environment configuration."""

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.agent.investigator.models import InvestigationLimits


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AIOPS_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app_name: str = Field(default="aiops-agent", min_length=1)
    environment: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "WARNING"
    model_name: str | None = Field(default=None, min_length=1)
    allowed_namespaces: set[str] = Field(default_factory=lambda: {"aiops-lab"})
    mcp_server_url: str | None = Field(default=None, min_length=1)
    investigation_limits: InvestigationLimits = Field(default_factory=InvestigationLimits)
