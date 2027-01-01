import hmac

from django.conf import settings
from django.utils import timezone

from apps.accounts.models import APIToken, User
from apps.mcp_server.services.mcp_oauth import resolve_oauth_access_token


def _resolve_static_token_user():
    """Return the primary active CEO/superuser account for static env token auth."""
    return (
        User.objects.filter(is_active=True, role=User.Role.CEO).order_by("id").first()
        or User.objects.filter(is_active=True, is_superuser=True).order_by("id").first()
    )


def authenticate_mcp_request(request):
    """
    Authenticate Bearer token using:
    1. Static Bearer token from settings.MCP_STATIC_TOKEN (hmac.compare_digest)
    2. OAuth 2.1 PKCE signed access token (Claude/ChatGPT Connectors)
    3. Per-user SHA-256 APIToken stored in the database
    """
    auth_header = request.META.get("HTTP_AUTHORIZATION", "").strip()
    if not auth_header.startswith("Bearer "):
        return None
    raw_token = auth_header[7:].strip()
    if not raw_token:
        return None

    # 1. Static env token
    static_token = (getattr(settings, "MCP_STATIC_TOKEN", "") or "").strip()
    if static_token and hmac.compare_digest(raw_token, static_token):
        return _resolve_static_token_user()

    # 2. OAuth 2.1 signed access token
    oauth_user = resolve_oauth_access_token(raw_token)
    if oauth_user:
        return oauth_user

    # 3. Per-user DB APIToken
    token_hash = APIToken.hash_token(raw_token)
    token = APIToken.objects.select_related("user").filter(token_hash=token_hash).first()
    if not token or not token.is_valid():
        return None
    APIToken.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
    return token.user
