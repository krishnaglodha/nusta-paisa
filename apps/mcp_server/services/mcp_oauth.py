import base64
import hashlib
import hmac
import secrets
from datetime import timedelta
from urllib.parse import urlparse

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.mcp_server.models import OAuthClient, OAuthCode

ACCESS_TOKEN_SALT = "nusta.mcp.oauth.access.v1"
REFRESH_TOKEN_SALT = "nusta.mcp.oauth.refresh.v1"

ALLOWED_REDIRECT_SUFFIXES = (
    "claude.ai",
    "claude.com",
    "anthropic.com",
    "chatgpt.com",
    "openai.com",
    "platform.openai.com",
)
ALLOWED_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ALLOWED_AUTH_METHODS = {"none", "client_secret_post", "client_secret_basic"}


class OAuthError(Exception):
    def __init__(self, error: str, description: str = "", status: int = 400):
        super().__init__(description or error)
        self.error = error
        self.description = description or error
        self.status = status


def _validate_redirect_uri(uri: str) -> str:
    if not isinstance(uri, str) or not uri.strip():
        raise OAuthError("invalid_redirect_uri", "Redirect URI must be a non-empty string.")
    uri = uri.strip()
    parsed = urlparse(uri)
    host = (parsed.hostname or "").lower()
    if parsed.scheme in ("http", "https") and host in ALLOWED_LOCAL_HOSTS:
        return uri
    if parsed.scheme == "https" and host:
        for allowed in ALLOWED_REDIRECT_SUFFIXES:
            if host == allowed or host.endswith(f".{allowed}"):
                return uri
    raise OAuthError(
        "invalid_redirect_uri",
        f"Redirect URI host '{host or uri}' is not allowed. Allowed: claude.ai, chatgpt.com, platform.openai.com, localhost.",
    )


def register_oauth_client(payload: dict) -> dict:
    """RFC 7591 Dynamic Client Registration."""
    if not isinstance(payload, dict):
        raise OAuthError("invalid_request", "Expected a JSON object.")

    redirect_uris = payload.get("redirect_uris")
    if not isinstance(redirect_uris, list) or not redirect_uris:
        raise OAuthError("invalid_redirect_uri", "redirect_uris must be a non-empty list.")
    validated_uris = [_validate_redirect_uri(u) for u in redirect_uris]

    client_name = str(payload.get("client_name") or "MCP Connector").strip()[:200]
    auth_method = str(payload.get("token_endpoint_auth_method") or "none").strip()
    if auth_method not in ALLOWED_AUTH_METHODS:
        auth_method = "none"

    client_id = f"np_{secrets.token_urlsafe(24)}"
    client = OAuthClient.objects.create(
        client_id=client_id,
        client_name=client_name,
        redirect_uris=validated_uris,
        token_endpoint_auth_method=auth_method,
    )
    return {
        "client_id": client.client_id,
        "client_name": client.client_name,
        "redirect_uris": client.redirect_uris,
        "token_endpoint_auth_method": client.token_endpoint_auth_method,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "client_id_issued_at": int(client.created_at.timestamp()),
    }


def issue_authorization_code(
    client: OAuthClient,
    user: User,
    redirect_uri: str,
    code_challenge: str,
    code_challenge_method: str = "S256",
    scope: str = "mcp",
) -> OAuthCode:
    if redirect_uri not in (client.redirect_uris or []):
        raise OAuthError("invalid_redirect_uri", "redirect_uri is not registered for this client.")
    if code_challenge_method != "S256":
        raise OAuthError("invalid_request", "Only PKCE code_challenge_method='S256' is supported.")
    if not code_challenge or len(code_challenge.strip()) < 20:
        raise OAuthError("invalid_request", "Missing or invalid PKCE code_challenge.")

    ttl = getattr(settings, "MCP_OAUTH_CODE_TTL", 300)
    return OAuthCode.objects.create(
        code=secrets.token_urlsafe(32),
        client=client,
        user=user,
        redirect_uri=redirect_uri,
        code_challenge=code_challenge.strip(),
        code_challenge_method="S256",
        scope=(scope or "mcp").strip() or "mcp",
        expires_at=timezone.now() + timedelta(seconds=ttl),
    )


def verify_pkce_s256(code_verifier: str, code_challenge: str) -> bool:
    if not code_verifier or not code_challenge:
        return False
    digest = hashlib.sha256(code_verifier.encode("ascii", errors="ignore")).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(computed, code_challenge.strip())


def _issue_token_pair(user: User, client_id: str, scope: str = "mcp") -> dict:
    access_ttl = int(getattr(settings, "MCP_OAUTH_ACCESS_TOKEN_TTL", 3600))
    now_ts = int(timezone.now().timestamp())
    claims = {
        "uid": user.pk,
        "cid": client_id,
        "scope": scope or "mcp",
        "iat": now_ts,
    }
    access_token = signing.dumps(claims, salt=ACCESS_TOKEN_SALT)
    refresh_token = signing.dumps(claims, salt=REFRESH_TOKEN_SALT)
    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": access_ttl,
        "refresh_token": refresh_token,
        "scope": scope or "mcp",
    }


def exchange_code_for_tokens(
    code: str,
    client_id: str,
    redirect_uri: str,
    code_verifier: str,
) -> dict:
    if not code or not client_id or not code_verifier:
        raise OAuthError("invalid_request", "code, client_id, and code_verifier are required.")

    with transaction.atomic():
        oauth_code = OAuthCode.objects.select_for_update().select_related("client", "user").filter(code=code).first()
        if not oauth_code:
            raise OAuthError("invalid_grant", "Invalid authorization code.")
        if oauth_code.is_used():
            raise OAuthError("invalid_grant", "Authorization code has already been used.")
        if oauth_code.is_expired():
            raise OAuthError("invalid_grant", "Authorization code has expired.")
        if oauth_code.client.client_id != client_id:
            raise OAuthError("invalid_grant", "client_id does not match authorization code.")
        if redirect_uri and oauth_code.redirect_uri != redirect_uri:
            raise OAuthError("invalid_grant", "redirect_uri does not match authorization code.")
        if not verify_pkce_s256(code_verifier, oauth_code.code_challenge):
            raise OAuthError("invalid_grant", "Invalid PKCE code_verifier.")
        if not oauth_code.user.is_active:
            raise OAuthError("invalid_grant", "User account is inactive.")

        oauth_code.used_at = timezone.now()
        oauth_code.save(update_fields=["used_at"])
        return _issue_token_pair(oauth_code.user, oauth_code.client.client_id, oauth_code.scope)


def refresh_access_token(refresh_token: str, client_id: str | None = None) -> dict:
    if not refresh_token:
        raise OAuthError("invalid_request", "refresh_token is required.")
    refresh_ttl = int(getattr(settings, "MCP_OAUTH_REFRESH_TOKEN_TTL", 30 * 24 * 3600))
    try:
        claims = signing.loads(refresh_token, salt=REFRESH_TOKEN_SALT, max_age=refresh_ttl)
    except signing.SignatureExpired as exc:
        raise OAuthError("invalid_grant", "Refresh token has expired.") from exc
    except signing.BadSignature as exc:
        raise OAuthError("invalid_grant", "Invalid refresh token.") from exc

    if client_id and claims.get("cid") != client_id:
        raise OAuthError("invalid_grant", "client_id does not match refresh token.")

    user = User.objects.filter(pk=claims.get("uid"), is_active=True).first()
    if not user:
        raise OAuthError("invalid_grant", "User account not found or inactive.")
    return _issue_token_pair(user, claims.get("cid", ""), claims.get("scope", "mcp"))


def resolve_oauth_access_token(raw_token: str) -> User | None:
    if not raw_token or ":" not in raw_token:
        return None
    access_ttl = int(getattr(settings, "MCP_OAUTH_ACCESS_TOKEN_TTL", 3600))
    try:
        claims = signing.loads(raw_token, salt=ACCESS_TOKEN_SALT, max_age=access_ttl)
    except Exception:
        return None
    return User.objects.filter(pk=claims.get("uid"), is_active=True).first()
