from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import APIToken, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("nusta-paisa Role", {"fields": ("role", "phone", "department")}),)
    list_display = ["username", "email", "first_name", "last_name", "role", "is_active"]
    list_filter = ["role", "is_active"]

    def _is_ceo_or_superuser(self, request):
        return bool(
            request.user
            and request.user.is_authenticated
            and (request.user.role == User.Role.CEO or request.user.is_superuser)
        )

    def has_module_permission(self, request):
        return self._is_ceo_or_superuser(request)

    def has_view_permission(self, request, obj=None):
        return self._is_ceo_or_superuser(request)

    def has_add_permission(self, request):
        return self._is_ceo_or_superuser(request)

    def has_change_permission(self, request, obj=None):
        return self._is_ceo_or_superuser(request)

    def has_delete_permission(self, request, obj=None):
        return self._is_ceo_or_superuser(request)


@admin.register(APIToken)
class APITokenAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "prefix", "is_active", "last_used_at", "expires_at"]
    list_filter = ["is_active"]
    readonly_fields = ["token_hash", "prefix", "created_at", "last_used_at"]
