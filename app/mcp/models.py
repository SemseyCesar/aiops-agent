from typing import Literal

from pydantic import Field

from app.models.base import StrictModel


class ToolRequest(StrictModel):
    name: Literal["list_pods", "get_pod", "get_pod_logs", "get_pod_events", "get_deployment"]
    namespace: str
    name_argument: str | None = None
    container: str | None = Field(default=None, max_length=63)
    tail_lines: int = Field(default=100, ge=1, le=500)
