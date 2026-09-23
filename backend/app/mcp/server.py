"""Official MCP SDK server adapter.

Sync/async boundary
-------------------
``mcp`` 1.12.4 registers tool handlers as ``async def`` and runs them on the
asyncio event loop that owns the in-memory transport. MediFlow's services are
synchronous SQLAlchemy. Each request therefore does::

    async handler -> asyncio.to_thread(McpGateway) -> sync Session -> services

The thread does the database work. The event loop is not blocked on that
call. This module does not introduce ``AsyncSession``, asyncpg, or async
repositories.

The server is constructed per connection. It holds no caller identity.
Identity arrives on that request's ``_meta`` and is parsed by the gateway.
"""

from __future__ import annotations

import asyncio
from typing import Any

import mcp.types as types
from mcp.server.lowlevel.server import Server
from mcp.shared.exceptions import McpError

from app.core.logging import get_logger
from app.mcp.errors import McpErrorCode, McpToolError
from app.mcp.gateway import McpGateway, McpToolFailure, McpToolSuccess
from app.mcp.profiles import SERVER_INSTRUCTIONS
from app.mcp.registry import McpToolDescriptor

logger = get_logger(__name__)


def build_sdk_server(gateway: McpGateway) -> Server:
    """Register list and call handlers on a fresh SDK server."""

    server: Server = Server("mediflow", version="0.1.0", instructions=SERVER_INSTRUCTIONS)

    async def list_tools(req: types.ListToolsRequest) -> types.ServerResult:
        meta = _meta_dict(None if req.params is None else req.params.meta)
        outcome = await asyncio.to_thread(gateway.list_tools, meta)
        if isinstance(outcome, McpToolFailure):
            raise _protocol_error(outcome.error)
        tools = [_sdk_tool(item) for item in outcome]
        return types.ServerResult(types.ListToolsResult(tools=tools))

    async def call_tool(req: types.CallToolRequest) -> types.ServerResult:
        params = req.params
        meta = _meta_dict(None if params is None else params.meta)
        name = "" if params is None else params.name
        arguments = {} if params is None or params.arguments is None else dict(params.arguments)
        try:
            outcome = await asyncio.to_thread(gateway.invoke, meta, name, arguments)
        except Exception:
            logger.warning("MCP async boundary failed (error_type=unexpected)")
            outcome = McpToolFailure(
                error=McpToolError(
                    McpErrorCode.INTERNAL_ERROR,
                    "The tool call could not be completed.",
                ),
                tool_name="invalid",
            )
        return _call_result(outcome)

    server.request_handlers[types.ListToolsRequest] = list_tools
    server.request_handlers[types.CallToolRequest] = call_tool
    return server


def _sdk_tool(item: McpToolDescriptor) -> types.Tool:
    return types.Tool(
        name=item.name,
        description=item.description,
        inputSchema=item.input_schema,
        outputSchema=item.output_schema,
    )


def _call_result(outcome: McpToolSuccess | McpToolFailure) -> types.ServerResult:
    if isinstance(outcome, McpToolSuccess):
        return types.ServerResult(
            types.CallToolResult(
                content=[types.TextContent(type="text", text="ok")],
                structuredContent=outcome.output,
                isError=False,
            )
        )
    body = {"error_code": outcome.error.code.value, "message": outcome.error.message}
    return types.ServerResult(
        types.CallToolResult(
            content=[types.TextContent(type="text", text=outcome.error.message)],
            structuredContent=body,
            isError=True,
        )
    )


def _protocol_error(error: McpToolError) -> McpError:
    return McpError(
        types.ErrorData(
            code=types.INVALID_PARAMS,
            message=error.message,
            data={"error_code": error.code.value},
        )
    )


def _meta_dict(meta: Any) -> dict[str, object] | None:
    if meta is None:
        return None
    extra = getattr(meta, "model_extra", None)
    if isinstance(extra, dict):
        return dict(extra)
    return {}
