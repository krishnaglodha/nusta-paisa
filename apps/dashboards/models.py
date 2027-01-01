from django.conf import settings
from django.db import models


class CustomDashboard(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    # Global default date window (optional; individual widgets can override)
    default_date_from = models.DateField(null=True, blank=True)
    default_date_to = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="custom_dashboards",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "name"]

    def __str__(self):
        return self.name


class DashboardWidget(models.Model):
    class WidgetType(models.TextChoices):
        KPI = "KPI", "KPI Stat Card"
        PROFIT = "PROFIT", "Profit Card (Received − Vendor Expense)"
        BAR = "BAR", "Bar Chart"
        LINE = "LINE", "Line Chart"
        DOUGHNUT = "DOUGHNUT", "Doughnut Chart"
        TABLE = "TABLE", "Filtered Data Table"

    class DataSource(models.TextChoices):
        INVOICE = "INVOICE", "Tax Invoices"
        PROFORMA = "PROFORMA", "Proforma Invoices"
        QUOTATION = "QUOTATION", "Quotations"
        VENDOR_PAYMENT = "VENDOR_PAYMENT", "Vendor Payments"
        PROFIT = "PROFIT", "Profit (Invoices Received − Vendor Expenses)"

    class Metric(models.TextChoices):
        COUNT = "COUNT", "Record Count"
        SUM_TOTAL = "SUM_TOTAL", "Total Amount (Gross)"
        SUM_PAID = "SUM_PAID", "Paid / Received Amount"
        SUM_BALANCE = "SUM_BALANCE", "Balance Due"
        SUM_TAX = "SUM_TAX", "GST / Tax Amount"
        SUM_TDS = "SUM_TDS", "TDS Amount"

    class GroupBy(models.TextChoices):
        MONTH = "MONTH", "Month"
        QUARTER = "QUARTER", "Quarter (Calendar)"
        CLIENT = "CLIENT", "Client"
        VENDOR = "VENDOR", "Vendor"
        STATUS = "STATUS", "Status"
        CURRENCY = "CURRENCY", "Currency"
        NONE = "NONE", "No Grouping (Single Total)"

    class CurrencyMode(models.TextChoices):
        ALL = "ALL", "All Currencies (Grouped Separately)"
        INR_ONLY = "INR_ONLY", "INR Only"
        NON_INR = "NON_INR", "International (Currency ≠ INR)"
        SPECIFIC = "SPECIFIC", "Specific Selected Currencies"

    class Width(models.TextChoices):
        THIRD = "1/3", "One-Third Width"
        HALF = "1/2", "Half Width"
        FULL = "full", "Full Width"

    dashboard = models.ForeignKey(CustomDashboard, on_delete=models.CASCADE, related_name="widgets")
    title = models.CharField(max_length=160)
    widget_type = models.CharField(max_length=20, choices=WidgetType.choices, default=WidgetType.BAR)
    data_source = models.CharField(max_length=25, choices=DataSource.choices, default=DataSource.INVOICE)
    metric = models.CharField(max_length=20, choices=Metric.choices, default=Metric.SUM_TOTAL)
    group_by = models.CharField(max_length=20, choices=GroupBy.choices, default=GroupBy.MONTH)
    width = models.CharField(max_length=10, choices=Width.choices, default=Width.HALF)
    sort_order = models.PositiveIntegerField(default=0)

    # Filter configuration
    currency_mode = models.CharField(max_length=15, choices=CurrencyMode.choices, default=CurrencyMode.ALL)
    currencies = models.ManyToManyField("core.Currency", blank=True)
    clients = models.ManyToManyField("clients.Client", blank=True)
    vendors = models.ManyToManyField("vendors.Vendor", blank=True)
    statuses = models.JSONField(default=list, blank=True)
    date_from = models.DateField(null=True, blank=True)
    date_to = models.DateField(null=True, blank=True)
    row_limit = models.PositiveIntegerField(default=25)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.dashboard.name} — {self.title}"
