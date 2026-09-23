"""Phase 9 MCP capability boundary.

Option A: this package is a tested, in-process tool layer. The Knowledge
Retrieval Agent and Documentation Agent prompts, context assembly, and LLM
calls are unchanged. A future phase may let a graph node call
:class:`app.mcp.client.McpToolClient`. That node must take ``actor_id`` and
``encounter_id`` from workflow state, not from model output.

The SDK transport is async. Tool work is synchronous and runs in a worker
thread. See ``app.mcp.server``.
"""

from app.mcp.client import InProcessMcpClient, McpToolClient
from app.mcp.errors import McpErrorCode, McpToolError
from app.mcp.identity import McpCaller
from app.mcp.profiles import McpCapabilityProfile, McpToolName
from app.mcp.runtime import MediFlowMcpRuntime

__all__ = [
    "InProcessMcpClient",
    "McpCaller",
    "McpCapabilityProfile",
    "McpErrorCode",
    "McpToolClient",
    "McpToolError",
    "McpToolName",
    "MediFlowMcpRuntime",
]
