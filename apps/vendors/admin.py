from django.contrib import admin

from .models import Vendor, VendorPayment


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "company_name",
        "category",
        "gstin",
        "default_tds_section",
        "default_tds_rate",
        "is_active",
    ]
    list_filter = ["category", "default_tds_section", "is_active"]


@admin.register(VendorPayment)
class VendorPaymentAdmin(admin.ModelAdmin):
    list_display = ["vendor", "bill_number", "bill_date", "total_bill_inr", "tds_amount", "net_payable", "status"]
    list_filter = ["status", "tds_section"]
