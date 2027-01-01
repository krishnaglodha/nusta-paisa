import json

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError

from apps.mcp_server.tools import TOOLS as MCP_TOOL_SPECS
from apps.mcp_server.tools import call_tool_for_user, list_tools_for_user

MCP_PROTOCOL_VERSION = getattr(settings, "MCP_PROTOCOL_VERSION", "2025-03-26")

SERVER_INFO = {
    "name": "nusta-paisa",
    "version": "1.1.0",
}


class MCPError(Exception):
    """Domain validation error returned to MCP clients."""

    def __init__(self, message: str, code: int = -32000, status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


def _rpc_result(req_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _rpc_error(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def dispatch_mcp_rpc(user, payload: dict) -> tuple[dict | None, int]:
    """
    Dispatch a single JSON-RPC 2.0 request or notification.
    Returns (response_dict_or_None, http_status).
    Notifications (no 'id' field) return (None, 202).
    """
    if not isinstance(payload, dict):
        return _rpc_error(None, -32600, "Invalid Request: expected JSON object."), 400

    has_id = "id" in payload
    req_id = payload.get("id")
    method = payload.get("method", "")
    params = payload.get("params") or {}

    if not isinstance(method, str) or not method:
        return _rpc_error(req_id, -32600, "Invalid Request: missing method."), 400

    # Any JSON-RPC notification (missing 'id') or initialized notification -> 202 empty body
    if method == "notifications/initialized" or (not has_id and method.startswith("notifications/")):
        return None, 202
    if not has_id:
        return None, 202

    if method == "initialize":
        return (
            _rpc_result(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}, "resources": {}},
                    "serverInfo": SERVER_INFO,
                },
            ),
            200,
        )

    if method == "ping":
        return _rpc_result(req_id, {}), 200

    if method == "tools/list":
        return _rpc_result(req_id, {"tools": list_tools_for_user(user)}), 200

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        if not tool_name:
            return _rpc_error(req_id, -32602, "Missing tool name."), 200
        try:
            data = call_tool_for_user(user, tool_name, arguments)
            return (
                _rpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}],
                        "isError": False,
                    },
                ),
                200,
            )
        except KeyError as exc:
            return _rpc_error(req_id, -32601, str(exc)), 200
        except PermissionError as exc:
            return _rpc_error(req_id, -32003, str(exc)), 403
        except (MCPError, ValidationError, ValueError, ObjectDoesNotExist) as exc:
            return (
                _rpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                ),
                200,
            )
        except Exception as exc:
            return (
                _rpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": f"Tool execution error: {exc}"}],
                        "isError": True,
                    },
                ),
                200,
            )

    if method == "resources/list":
        resources = [
            {
                "uri": "nusta://rates/latest",
                "name": "Latest Exchange Rates",
                "description": "Active currencies and latest INR exchange rates.",
                "mimeType": "application/json",
            }
        ]
        if getattr(user, "is_ceo", False) or getattr(user, "is_superuser", False):
            resources.insert(
                0,
                {
                    "uri": "nusta://company/settings",
                    "name": "Company Settings",
                    "description": "Company profile, GST/LUT details, and invoice defaults.",
                    "mimeType": "application/json",
                },
            )
        return _rpc_result(req_id, {"resources": resources}), 200

    if method == "resources/read":
        uri = params.get("uri", "")
        try:
            if uri == "nusta://company/settings":
                data = call_tool_for_user(user, "get_company_settings", {})
            elif uri == "nusta://rates/latest":
                data = call_tool_for_user(user, "list_currencies", {})
            else:
                return _rpc_error(req_id, -32602, f"Unknown resource URI: {uri}"), 200
            return (
                _rpc_result(
                    req_id,
                    {
                        "contents": [
                            {"uri": uri, "mimeType": "application/json", "text": json.dumps(data, default=str)}
                        ]
                    },
                ),
                200,
            )
        except PermissionError as exc:
            return _rpc_error(req_id, -32003, str(exc)), 403

    return _rpc_error(req_id, -32601, f"Method not found: {method}"), 200


def dispatch_mcp_payload(user, payload) -> tuple[dict | list | None, int]:
    """Handle either a single JSON-RPC object or a batch JSON-RPC array."""
    if isinstance(payload, list):
        if not payload:
            return _rpc_error(None, -32600, "Invalid Request: empty batch."), 400
        responses = []
        for item in payload:
            body, _status = dispatch_mcp_rpc(user, item)
            if body is not None:
                responses.append(body)
        if not responses:
            return None, 202
        return responses, 200
    return dispatch_mcp_rpc(user, payload)


__all__ = [
    "MCP_PROTOCOL_VERSION",
    "MCP_TOOL_SPECS",
    "MCPError",
    "SERVER_INFO",
    "dispatch_mcp_payload",
    "dispatch_mcp_rpc",
]
