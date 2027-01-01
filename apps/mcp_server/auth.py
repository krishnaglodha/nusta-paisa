from django.utils import timezone

from apps.accounts.models import APIToken


def authenticate_mcp_request(request):
    """Authenticate Bearer token and return User or None."""
    auth_header = request.META.get("HTTP_AUTHORIZATION", "").strip()
    if not auth_header.startswith("Bearer "):
        return None
    raw_token = auth_header[7:].strip()
    if not raw_token:
        return None
    token_hash = APIToken.hash_token(raw_token)
    token = APIToken.objects.select_related("user").filter(token_hash=token_hash).first()
    if not token or not token.is_valid():
        return None
    APIToken.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
    return token.user
