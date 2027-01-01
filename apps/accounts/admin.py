from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import APIToken, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("nusta-paisa Role", {"fields": ("role", "phone", "department")}),)
    list_display = ["username", "email", "first_name", "last_name", "role", "is_active"]
    list_filter = ["role", "is_active"]


@admin.register(APIToken)
class APITokenAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "prefix", "is_active", "last_used_at", "expires_at"]
    list_filter = ["is_active"]
    readonly_fields = ["token_hash", "prefix", "created_at", "last_used_at"]
