"""Process-local MCP composition root.

Creating a runtime does not open a database connection and does not start a
network listener. Each tool call opens a short-lived sync session through
the existing session factory.
"""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.mcp.client import InProcessMcpClient
from app.mcp.gateway import McpGateway
from app.mcp.metrics import McpMetrics
from app.mcp.registry import McpToolRegistry, build_default_registry


class MediFlowMcpRuntime:
    def __init__(self, gateway: McpGateway) -> None:
        self._gateway = gateway

    @classmethod
    def create(
        cls,
        settings: Settings,
        *,
        session_factory: Callable[[], Session] | None = None,
        registry: McpToolRegistry | None = None,
    ) -> MediFlowMcpRuntime:
        gateway = McpGateway(
            settings,
            registry or build_default_registry(),
            McpMetrics(),
            session_factory=session_factory,
        )
        return cls(gateway)

    @property
    def gateway(self) -> McpGateway:
        return self._gateway

    @property
    def registry(self) -> McpToolRegistry:
        return self._gateway.registry

    @property
    def metrics(self) -> McpMetrics:
        return self._gateway.metrics

    def client(self) -> InProcessMcpClient:
        return InProcessMcpClient(self._gateway)
