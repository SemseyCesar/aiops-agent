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
    host: str = Field(default="0.0.0.0", min_length=1)
    port: int = Field(default=8000, ge=1, le=65535)
    uvicorn_access_log: bool = False
    uvicorn_proxy_headers: bool = True
    uvicorn_forwarded_allow_ips: str = "127.0.0.1"
    uvicorn_timeout_keep_alive: int = Field(default=5, ge=0)
    uvicorn_timeout_graceful_shutdown: int | None = Field(default=None, ge=0)
    uvicorn_limit_concurrency: int | None = Field(default=None, gt=0)
    uvicorn_limit_max_requests: int | None = Field(default=None, gt=0)
    uvicorn_server_header: bool = True
    uvicorn_date_header: bool = True
    model_name: str | None = Field(default=None, min_length=1)
    allowed_namespaces: set[str] = Field(default_factory=lambda: {"aiops-lab"})
    mcp_server_url: str | None = Field(default=None, min_length=1)
    investigation_limits: InvestigationLimits = Field(default_factory=InvestigationLimits)
