import json
import uuid
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

from .auth import authenticate_mcp_request
from .models import OAuthClient
from .services.mcp_oauth import (
    OAuthError,
    exchange_code_for_tokens,
    issue_authorization_code,
    refresh_access_token,
    register_oauth_client,
)
from .services.mcp_service import MCP_PROTOCOL_VERSION, dispatch_mcp_payload


def _base_url(request) -> str:
    scheme = "https" if request.is_secure() else "http"
    return f"{scheme}://{request.get_host()}"


def _add_cors_headers(response: HttpResponse) -> HttpResponse:
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    response["Access-Control-Allow-Headers"] = (
        "Authorization, Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version"
    )
    response["Access-Control-Expose-Headers"] = "Mcp-Session-Id, MCP-Protocol-Version"
    return response


def _add_mcp_headers(response: HttpResponse, session_id: str) -> HttpResponse:
    _add_cors_headers(response)
    response["Mcp-Session-Id"] = session_id
    response["MCP-Protocol-Version"] = MCP_PROTOCOL_VERSION
    return response


def _rpc_error_response(req_id, code: int, message: str, status: int, session_id: str) -> JsonResponse:
    resp = JsonResponse(
        {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}},
        status=status,
    )
    return _add_mcp_headers(resp, session_id)


def _oauth_error_response(error: str, description: str, status: int = 400) -> JsonResponse:
    resp = JsonResponse({"error": error, "error_description": description}, status=status)
    return _add_cors_headers(resp)


@csrf_exempt
def mcp_endpoint(request):
    """
    Streamable HTTP Remote MCP endpoint (spec 2025-03-26).
    Supports /api/mcp, /api/mcp/, /mcp, and /mcp/ without 301 redirects.
    """
    session_id = request.META.get("HTTP_MCP_SESSION_ID", "").strip() or uuid.uuid4().hex

    if request.method == "OPTIONS":
        return _add_mcp_headers(HttpResponse(status=204), session_id)

    if request.method == "GET":
        resp = HttpResponse(status=405)
        resp["Allow"] = "POST, DELETE, OPTIONS"
        return _add_mcp_headers(resp, session_id)

    if request.method == "DELETE":
        return _add_mcp_headers(HttpResponse(status=200), session_id)

    if request.method != "POST":
        resp = _rpc_error_response(None, -32600, "Method not allowed", status=405, session_id=session_id)
        resp["Allow"] = "POST, DELETE, OPTIONS"
        return resp

    user = authenticate_mcp_request(request)
    if not user:
        resource_meta = f"{_base_url(request)}/.well-known/oauth-protected-resource{request.path}"
        resp = JsonResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32001, "message": "Unauthorized: valid Bearer token required."},
            },
            status=401,
        )
        resp["WWW-Authenticate"] = f'Bearer realm="nusta-paisa MCP", resource_metadata="{resource_meta}"'
        return _add_mcp_headers(resp, session_id)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except Exception:
        return _rpc_error_response(None, -32700, "Parse error: invalid JSON.", status=400, session_id=session_id)

    body, status = dispatch_mcp_payload(user, payload)
    if body is None:
        return _add_mcp_headers(HttpResponse(status=status), session_id)

    resp = JsonResponse(body, status=status, safe=isinstance(body, dict))
    return _add_mcp_headers(resp, session_id)


# ===================== .well-known OAuth Discovery (RFC 9728 / RFC 8414) =====================


@csrf_exempt
def oauth_protected_resource_view(request, resource_path: str = "/api/mcp"):
    if request.method == "OPTIONS":
        return _add_cors_headers(HttpResponse(status=204))
    base = _base_url(request)
    data = {
        "resource": f"{base}{resource_path}",
        "authorization_servers": [base],
        "bearer_methods_supported": ["header"],
        "scopes_supported": ["mcp"],
        "resource_name": "nusta-paisa Remote MCP",
    }
    return _add_cors_headers(JsonResponse(data))


@csrf_exempt
def oauth_authorization_server_view(request):
    if request.method == "OPTIONS":
        return _add_cors_headers(HttpResponse(status=204))
    base = _base_url(request)
    data = {
        "issuer": base,
        "authorization_endpoint": f"{base}/api/oauth/authorize",
        "token_endpoint": f"{base}/api/oauth/token",
        "registration_endpoint": f"{base}/api/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
        "scopes_supported": ["mcp"],
    }
    return _add_cors_headers(JsonResponse(data))


# ===================== OAuth 2.1 + PKCE (S256) Endpoints =====================


@csrf_exempt
def oauth_register_view(request):
    if request.method == "OPTIONS":
        return _add_cors_headers(HttpResponse(status=204))
    if request.method != "POST":
        return _oauth_error_response("invalid_request", "Method not allowed.", status=405)
    try:
        payload = json.loads(request.body.decode("utf-8"))
        data = register_oauth_client(payload)
        return _add_cors_headers(JsonResponse(data, status=201))
    except OAuthError as exc:
        return _oauth_error_response(exc.error, exc.description, status=exc.status)
    except Exception:
        return _oauth_error_response("invalid_request", "Invalid JSON payload.", status=400)


@login_required
def oauth_authorize_view(request):
    if not (request.user.is_superuser or request.user.is_staff or getattr(request.user, "is_ceo", False)):
        return render(
            request,
            "mcp_server/oauth_authorize.html",
            {"error": "Only CEO / staff accounts can authorize remote MCP connectors."},
            status=403,
        )

    params = request.POST if request.method == "POST" else request.GET
    client_id = (params.get("client_id") or "").strip()
    redirect_uri = (params.get("redirect_uri") or "").strip()
    response_type = (params.get("response_type") or "code").strip()
    code_challenge = (params.get("code_challenge") or "").strip()
    code_challenge_method = (params.get("code_challenge_method") or "S256").strip()
    scope = (params.get("scope") or "mcp").strip()
    state = (params.get("state") or "").strip()

    client = OAuthClient.objects.filter(client_id=client_id).first()
    if not client:
        return render(
            request,
            "mcp_server/oauth_authorize.html",
            {"error": "Unknown or unregistered OAuth client_id."},
            status=400,
        )
    if redirect_uri not in (client.redirect_uris or []):
        return render(
            request,
            "mcp_server/oauth_authorize.html",
            {"error": "Invalid redirect_uri for this OAuth client."},
            status=400,
        )
    if response_type != "code":
        return render(
            request,
            "mcp_server/oauth_authorize.html",
            {"error": "Only response_type=code is supported."},
            status=400,
        )
    if code_challenge_method != "S256" or not code_challenge:
        return render(
            request,
            "mcp_server/oauth_authorize.html",
            {"error": "PKCE code_challenge with code_challenge_method=S256 is required."},
            status=400,
        )

    if request.method == "POST":
        action = request.POST.get("decision", "deny")
        if action != "allow":
            q = {"error": "access_denied"}
            if state:
                q["state"] = state
            sep = "&" if "?" in redirect_uri else "?"
            return HttpResponse(status=302, headers={"Location": f"{redirect_uri}{sep}{urlencode(q)}"})

        try:
            oauth_code = issue_authorization_code(
                client=client,
                user=request.user,
                redirect_uri=redirect_uri,
                code_challenge=code_challenge,
                code_challenge_method=code_challenge_method,
                scope=scope,
            )
        except OAuthError as exc:
            return render(
                request,
                "mcp_server/oauth_authorize.html",
                {"error": exc.description},
                status=exc.status,
            )

        q = {"code": oauth_code.code}
        if state:
            q["state"] = state
        sep = "&" if "?" in redirect_uri else "?"
        return HttpResponse(status=302, headers={"Location": f"{redirect_uri}{sep}{urlencode(q)}"})

    return render(
        request,
        "mcp_server/oauth_authorize.html",
        {
            "oauth_client": client,
            "redirect_uri": redirect_uri,
            "response_type": response_type,
            "code_challenge": code_challenge,
            "code_challenge_method": code_challenge_method,
            "scope": scope,
            "state": state,
        },
    )


def _parse_token_request_data(request) -> dict:
    ctype = (request.META.get("CONTENT_TYPE") or "").lower()
    if "application/json" in ctype:
        try:
            data = json.loads(request.body.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {k: v for k, v in request.POST.items()}


@csrf_exempt
def oauth_token_view(request):
    if request.method == "OPTIONS":
        return _add_cors_headers(HttpResponse(status=204))
    if request.method != "POST":
        return _oauth_error_response("invalid_request", "Method not allowed.", status=405)

    data = _parse_token_request_data(request)
    grant_type = (data.get("grant_type") or "").strip()

    try:
        if grant_type == "authorization_code":
            tokens = exchange_code_for_tokens(
                code=(data.get("code") or "").strip(),
                client_id=(data.get("client_id") or "").strip(),
                redirect_uri=(data.get("redirect_uri") or "").strip(),
                code_verifier=(data.get("code_verifier") or "").strip(),
            )
            return _add_cors_headers(JsonResponse(tokens))

        if grant_type == "refresh_token":
            tokens = refresh_access_token(
                refresh_token=(data.get("refresh_token") or "").strip(),
                client_id=(data.get("client_id") or "").strip() or None,
            )
            return _add_cors_headers(JsonResponse(tokens))

        return _oauth_error_response(
            "unsupported_grant_type",
            f"Grant type '{grant_type}' is not supported.",
            status=400,
        )
    except OAuthError as exc:
        return _oauth_error_response(exc.error, exc.description, status=exc.status)
