from django.contrib import admin

from .models import CompanyBankAccount, CompanySettings, Currency, DocumentSequence, ExchangeRate


@admin.register(CompanyBankAccount)
class CompanyBankAccountAdmin(admin.ModelAdmin):
    list_display = ["label", "bank_name", "account_number", "ifsc_code", "currency", "is_default", "is_active"]
    list_filter = ["is_default", "is_active", "currency"]


@admin.register(CompanySettings)
class CompanySettingsAdmin(admin.ModelAdmin):
    list_display = ["company_name", "gstin", "state_code", "brevo_enabled"]


@admin.register(Currency)
class CurrencyAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "symbol", "is_base", "is_active", "fallback_rate_to_inr"]
    list_filter = ["is_active", "is_base"]


@admin.register(ExchangeRate)
class ExchangeRateAdmin(admin.ModelAdmin):
    list_display = ["currency", "rate_to_inr", "source", "fetched_at"]
    list_filter = ["currency", "source"]


@admin.register(DocumentSequence)
class DocumentSequenceAdmin(admin.ModelAdmin):
    list_display = ["doc_type", "financial_year", "last_number"]
