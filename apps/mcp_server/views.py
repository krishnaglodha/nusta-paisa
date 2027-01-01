import json

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .auth import authenticate_mcp_request
from .tools import call_tool_for_user, list_tools_for_user


def _rpc_error(req_id, code: int, message: str, status: int = 200):
    return JsonResponse(
        {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}},
        status=status,
    )


def _rpc_result(req_id, result):
    return JsonResponse({"jsonrpc": "2.0", "id": req_id, "result": result})


@csrf_exempt
def mcp_endpoint(request):
    if request.method == "OPTIONS":
        return HttpResponse(status=204)
    if request.method == "GET":
        return JsonResponse(
            {
                "name": "nusta-paisa-mcp",
                "transport": "streamable-http",
                "protocolVersion": "2025-03-26",
                "status": "ok",
            }
        )
    if request.method != "POST":
        return _rpc_error(None, -32600, "Method not allowed", status=405)

    user = authenticate_mcp_request(request)
    if not user:
        return _rpc_error(None, -32001, "Unauthorized: valid Bearer API token required.", status=401)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except Exception:
        return _rpc_error(None, -32700, "Parse error: invalid JSON.", status=400)

    req_id = payload.get("id")
    method = payload.get("method", "")
    params = payload.get("params") or {}

    if method == "initialize":
        return _rpc_result(
            req_id,
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False}},
                "serverInfo": {"name": "nusta-paisa", "version": "1.0.0"},
            },
        )
    if method == "notifications/initialized":
        return HttpResponse(status=202)
    if method == "ping":
        return _rpc_result(req_id, {})
    if method == "tools/list":
        return _rpc_result(req_id, {"tools": list_tools_for_user(user)})
    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            data = call_tool_for_user(user, tool_name, arguments)
            return _rpc_result(
                req_id,
                {"content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}]},
            )
        except KeyError as exc:
            return _rpc_error(req_id, -32601, str(exc))
        except PermissionError as exc:
            return _rpc_error(req_id, -32003, str(exc), status=403)
        except Exception as exc:
            return _rpc_result(
                req_id,
                {
                    "isError": True,
                    "content": [{"type": "text", "text": f"Tool execution error: {exc}"}],
                },
            )
    if method == "resources/list":
        resources = []
        if user.is_ceo:
            resources.append(
                {"uri": "nusta://company/settings", "name": "Company Settings", "mimeType": "application/json"}
            )
        resources.append(
            {"uri": "nusta://rates/latest", "name": "Latest Exchange Rates", "mimeType": "application/json"}
        )
        return _rpc_result(req_id, {"resources": resources})
    if method == "resources/read":
        uri = params.get("uri", "")
        try:
            if uri == "nusta://company/settings":
                data = call_tool_for_user(user, "get_company_settings", {})
            elif uri == "nusta://rates/latest":
                data = call_tool_for_user(user, "list_currencies", {})
            else:
                return _rpc_error(req_id, -32602, f"Unknown resource URI: {uri}")
            return _rpc_result(
                req_id,
                {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(data, default=str)}]},
            )
        except PermissionError as exc:
            return _rpc_error(req_id, -32003, str(exc), status=403)

    return _rpc_error(req_id, -32601, f"Method not found: {method}")
