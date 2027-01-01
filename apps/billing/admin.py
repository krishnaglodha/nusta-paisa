from django.contrib import admin

from .models import (
    Invoice,
    InvoiceItem,
    InvoicePayment,
    ProformaInvoice,
    ProformaInvoiceItem,
    Quotation,
    QuotationItem,
    RecurringInvoiceSchedule,
)


class QuotationItemInline(admin.TabularInline):
    model = QuotationItem
    extra = 0


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):
    list_display = ["number", "client", "issue_date", "grand_total", "status", "created_by"]
    list_filter = ["status", "tax_type"]
    inlines = [QuotationItemInline]


class ProformaItemInline(admin.TabularInline):
    model = ProformaInvoiceItem
    extra = 0


@admin.register(ProformaInvoice)
class ProformaAdmin(admin.ModelAdmin):
    list_display = ["number", "client", "issue_date", "grand_total", "status", "created_by"]
    list_filter = ["status", "tax_type"]
    inlines = [ProformaItemInline]


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ["number", "client", "issue_date", "due_date", "grand_total", "balance_due", "status"]
    list_filter = ["status", "tax_type"]
    inlines = [InvoiceItemInline]


@admin.register(InvoicePayment)
class InvoicePaymentAdmin(admin.ModelAdmin):
    list_display = ["invoice", "payment_date", "amount_received", "tds_deducted", "payment_mode"]


@admin.register(RecurringInvoiceSchedule)
class RecurringScheduleAdmin(admin.ModelAdmin):
    list_display = [
        "template_invoice",
        "frequency",
        "next_run_date",
        "delivery_mode",
        "status",
        "occurrences_generated",
    ]
    list_filter = ["status", "frequency", "delivery_mode"]
