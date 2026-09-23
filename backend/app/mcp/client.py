"""MCP client abstraction.

Agents depend on :class:`McpToolClient`, not on the SDK session type. The
in-process implementation speaks the official protocol over the SDK's
memory transport and puts caller identity in request ``_meta``, never in
tool arguments.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any, Protocol

import mcp.types as types
from mcp.shared.exceptions import McpError
from mcp.shared.memory import create_connected_server_and_client_session

from app.mcp.errors import McpErrorCode, McpToolError
from app.mcp.gateway import McpGateway
from app.mcp.identity import McpCaller
from app.mcp.registry import McpToolDescriptor
from app.mcp.server import build_sdk_server

_READ_TIMEOUT = timedelta(seconds=30)


class McpToolClient(Protocol):
    async def list_tools(self, caller: McpCaller) -> list[McpToolDescriptor]: ...

    async def call_tool(
        self,
        caller: McpCaller,
        name: str,
        arguments: Mapping[str, object],
    ) -> dict[str, Any]: ...


class InProcessMcpClient:
    """One SDK session per call. The server object is not reused across callers."""

    def __init__(self, gateway: McpGateway) -> None:
        self._gateway = gateway

    async def list_tools(self, caller: McpCaller) -> list[McpToolDescriptor]:
        server = build_sdk_server(self._gateway)
        request = types.ClientRequest(
            types.ListToolsRequest.model_validate(
                {"method": "tools/list", "params": {"_meta": caller.meta()}}
            )
        )
        try:
            async with create_connected_server_and_client_session(
                server, read_timeout_seconds=_READ_TIMEOUT
            ) as session:
                result = await session.send_request(request, types.ListToolsResult)
        except McpError as exc:
            raise _from_protocol(exc) from exc
        return [
            McpToolDescriptor(
                name=tool.name,
                description=tool.description or "",
                input_schema=dict(tool.inputSchema),
                output_schema=dict(tool.outputSchema or {}),
            )
            for tool in result.tools
        ]

    async def call_tool(
        self,
        caller: McpCaller,
        name: str,
        arguments: Mapping[str, object],
    ) -> dict[str, Any]:
        server = build_sdk_server(self._gateway)
        request = types.ClientRequest(
            types.CallToolRequest.model_validate(
                {
                    "method": "tools/call",
                    "params": {
                        "name": name,
                        "arguments": _plain_arguments(arguments),
                        "_meta": caller.meta(),
                    },
                }
            )
        )
        try:
            async with create_connected_server_and_client_session(
                server, read_timeout_seconds=_READ_TIMEOUT
            ) as session:
                result = await session.send_request(request, types.CallToolResult)
        except McpError as exc:
            raise _from_protocol(exc) from exc
        return _parse_call_result(result)


def _parse_call_result(result: types.CallToolResult) -> dict[str, Any]:
    structured = result.structuredContent
    if result.isError:
        code = McpErrorCode.INTERNAL_ERROR
        message = "The tool call could not be completed."
        if isinstance(structured, dict):
            raw_code = structured.get("error_code")
            raw_message = structured.get("message")
            if isinstance(raw_code, str):
                try:
                    code = McpErrorCode(raw_code)
                except ValueError:
                    code = McpErrorCode.INTERNAL_ERROR
            if isinstance(raw_message, str) and raw_message:
                message = raw_message
        raise McpToolError(code, message)
    if not isinstance(structured, dict):
        raise McpToolError(McpErrorCode.INTERNAL_ERROR, "The tool call could not be completed.")
    return structured


def _from_protocol(exc: McpError) -> McpToolError:
    data = exc.error.data if isinstance(exc.error.data, dict) else {}
    raw_code = data.get("error_code") if isinstance(data, dict) else None
    try:
        code = McpErrorCode(raw_code) if isinstance(raw_code, str) else McpErrorCode.INTERNAL_ERROR
    except ValueError:
        code = McpErrorCode.INTERNAL_ERROR
    message = exc.error.message or "The tool call could not be completed."
    return McpToolError(code, message)


def _plain_arguments(arguments: Mapping[str, object]) -> dict[str, Any]:
    try:
        encoded = json.dumps(_jsonable(dict(arguments)))
    except McpToolError:
        raise
    except (TypeError, ValueError) as exc:
        raise McpToolError(
            McpErrorCode.VALIDATION_ERROR,
            "The tool arguments are invalid.",
        ) from exc
    loaded = json.loads(encoded)
    if not isinstance(loaded, dict):
        raise McpToolError(McpErrorCode.VALIDATION_ERROR, "The tool arguments are invalid.")
    return loaded


def _jsonable(value: object) -> object:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if value is None or isinstance(value, str | int | float | bool):
        return value
    raise McpToolError(McpErrorCode.VALIDATION_ERROR, "The tool arguments are invalid.")
