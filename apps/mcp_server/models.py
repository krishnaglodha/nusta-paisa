from django.conf import settings
from django.db import models
from django.utils import timezone


class OAuthClient(models.Model):
    """Dynamically registered OAuth 2.1 client (RFC 7591)."""

    client_id = models.CharField(max_length=120, unique=True, db_index=True)
    client_name = models.CharField(max_length=200, blank=True, default="MCP Client")
    redirect_uris = models.JSONField(default=list)
    token_endpoint_auth_method = models.CharField(max_length=40, default="none")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.client_name} ({self.client_id})"


class OAuthCode(models.Model):
    """Short-lived single-use OAuth 2.1 authorization code with PKCE S256."""

    code = models.CharField(max_length=128, unique=True, db_index=True)
    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name="codes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mcp_oauth_codes")
    redirect_uri = models.URLField(max_length=500)
    code_challenge = models.CharField(max_length=255)
    code_challenge_method = models.CharField(max_length=10, default="S256")
    scope = models.CharField(max_length=200, default="mcp")
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"OAuthCode({self.client.client_id} -> {self.user.username})"

    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    def is_used(self) -> bool:
        return self.used_at is not None
