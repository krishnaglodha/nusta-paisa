from django.contrib import admin

from .models import FinanceDocument


@admin.register(FinanceDocument)
class FinanceDocumentAdmin(admin.ModelAdmin):
    list_display = [
        "title",
        "category",
        "bank_account_label",
        "statement_month",
        "statement_year",
        "financial_year",
        "uploaded_by",
    ]
    list_filter = ["category", "financial_year", "statement_year"]
