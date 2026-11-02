"""Mock MCP invocation boundary; contains no Kubernetes client or network transport."""

from typing import Any, Protocol

from app.mcp.models import ToolRequest


class ToolInvoker(Protocol):
    async def call_tool(self, request: ToolRequest) -> dict[str, Any]: ...
