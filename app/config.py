"""Validated, nested application configuration loaded from YAML."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.services.investigation import InvestigationLimits


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppSettings(ConfigModel):
    name: str = Field(default="aiops-agent", min_length=1)
    environment: Literal["local", "test", "production"] = "local"
    allowed_namespaces: set[str] = Field(default_factory=set)


class LoggingSettings(ConfigModel):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "WARNING"


class ServerSettings(ConfigModel):
    host: str = Field(default="0.0.0.0", min_length=1)
    port: int = Field(default=8000, ge=1, le=65535)
    access_log: bool = False
    proxy_headers: bool = True
    forwarded_allow_ips: str = "127.0.0.1"
    timeout_keep_alive: int = Field(default=5, ge=0)
    timeout_graceful_shutdown: int | None = Field(default=None, ge=0)
    limit_concurrency: int | None = Field(default=None, gt=0)
    limit_max_requests: int | None = Field(default=None, gt=0)
    server_header: bool = True
    date_header: bool = True

class InvestigationSettings(InvestigationLimits):
    pass

class ModelSettings(ConfigModel):
    model_name: str | None = Field(default=None, min_length=1)
    model_provider: str | None = Field(default=None, min_length=1)
    base_url: str | None = Field(default=None, min_length=1)


class InvestigatorSettings(ConfigModel):
    model: ModelSettings = Field(default_factory=ModelSettings)
    mcp_server_url: str | None = Field(default=None, min_length=1)
    limits: InvestigationSettings = Field(default_factory=InvestigationLimits)


class Settings(ConfigModel):
    app: AppSettings = Field(default_factory=AppSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    server: ServerSettings = Field(default_factory=ServerSettings)
    investigator: InvestigatorSettings = Field(default_factory=InvestigatorSettings)

    @classmethod
    def from_yaml(cls, path: str | Path = "config.yaml") -> "Settings":
        """Load a YAML mapping; missing files and invalid settings fail at startup."""
        with Path(path).open(encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
        return cls.model_validate({} if data is None else data)
