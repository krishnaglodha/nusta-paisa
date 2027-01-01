from django.contrib import admin

from .models import EmailLog


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ["email_type", "document_number", "recipient", "status", "sent_at", "created_at"]
    list_filter = ["email_type", "status"]
