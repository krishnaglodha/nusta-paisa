from django.contrib import admin

from .models import ChecklistItem


@admin.register(ChecklistItem)
class ChecklistItemAdmin(admin.ModelAdmin):
    list_display = [
        "document_number",
        "direction",
        "party_name",
        "financial_year",
        "gst_amount_inr",
        "gst_status",
        "tds_amount_inr",
        "tds_status",
    ]
    list_filter = ["direction", "financial_year", "gst_status", "tds_status"]
