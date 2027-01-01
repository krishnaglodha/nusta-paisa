from django.contrib import admin

from .models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "company_name",
        "currency",
        "gst_treatment",
        "state_code",
        "gstin",
        "created_by",
        "is_active",
    ]
    list_filter = ["gst_treatment", "currency", "is_active"]
    search_fields = ["name", "company_name", "email", "gstin"]
