from django.contrib import admin

from .models import OAuthClient, OAuthCode


@admin.register(OAuthClient)
class OAuthClientAdmin(admin.ModelAdmin):
    list_display = ["client_name", "client_id", "token_endpoint_auth_method", "created_at"]
    search_fields = ["client_name", "client_id"]


@admin.register(OAuthCode)
class OAuthCodeAdmin(admin.ModelAdmin):
    list_display = ["client", "user", "scope", "expires_at", "used_at", "created_at"]
    list_filter = ["code_challenge_method"]
