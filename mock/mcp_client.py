"""Mock MCP invocation boundary; contains no Kubernetes client or network transport."""

import copy
from typing import Any

from app.mcp.models import ToolRequest


class MockMCPClient:
    """Return explicit fixtures by tool name. Never fabricates missing responses."""

    def __init__(self, responses: dict[str, dict[str, Any]]):
        self.responses = copy.deepcopy(responses)
        self.calls: list[ToolRequest] = []

    async def call_tool(self, request: ToolRequest) -> dict[str, Any]:
        self.calls.append(request.model_copy(deep=True))
        if request.name not in self.responses:
            raise LookupError("No mocked response configured")
        return copy.deepcopy(self.responses[request.name])


mock_tools = MockMCPClient(
    {
        "get_pod": {
            "phase": "Running",
            "containers": [
                {
                    "name": "web",
                    "ready": False,
                    "restart_count": 7,
                    "waiting_reason": "CrashLoopBackOff",
                }
            ],
        },
        "list_pods": {"items": [{"name": "web-123", "phase": "Running"}]},
        "get_pod_logs": {
            "container": "web",
            "logs": "Startup failed: required environment variable DATABASE_URL is missing",
        },
        "get_pod_events": {
            "items": [{"reason": "BackOff", "message": "Back-off restarting container web"}]
        },
        "get_deployment": {
            "name": "web",
            "replicas": 1,
            "available_replicas": 0,
            "containers": [{"name": "web", "env": []}],
        },
    }
)
