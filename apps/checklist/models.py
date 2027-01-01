from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.billing.models import Invoice
from apps.core.constants import MONTH_MAP
from apps.vendors.models import VendorPayment


class ChecklistItem(models.Model):
    class Direction(models.TextChoices):
        RECEIVABLE = "RECEIVABLE", "Received / Client (Output GST & TDS Receivable)"
        PAYABLE = "PAYABLE", "Paid / Vendor (GST ITC & TDS Payable)"

    class GSTStatus(models.TextChoices):
        NOT_APPLICABLE = "NOT_APPLICABLE", "N/A"
        PENDING = "PENDING", "Pending Filing / Recon"
        FILED = "FILED", "Filed (GSTR-1 / 3B)"
        RECONCILED = "RECONCILED", "Reconciled (GSTR-2B)"

    class TDSStatus(models.TextChoices):
        NOT_APPLICABLE = "NOT_APPLICABLE", "N/A"
        PENDING = "PENDING", "Pending"
        DEPOSITED = "DEPOSITED", "Deposited / Filed (26Q)"
        VERIFIED_26AS = "VERIFIED_26AS", "Verified in 26AS / AIS"

    direction = models.CharField(max_length=15, choices=Direction.choices, db_index=True)
    invoice = models.OneToOneField(
        Invoice, on_delete=models.CASCADE, null=True, blank=True, related_name="checklist_item"
    )
    vendor_payment = models.OneToOneField(
        VendorPayment, on_delete=models.CASCADE, null=True, blank=True, related_name="checklist_item"
    )

    party_name = models.CharField(max_length=200)
    party_gstin = models.CharField(max_length=20, blank=True)
    document_number = models.CharField(max_length=80)
    transaction_date = models.DateField(db_index=True)
    financial_year = models.CharField(max_length=9, db_index=True)
    period_month = models.PositiveSmallIntegerField(db_index=True)
    period_year = models.PositiveSmallIntegerField(db_index=True)

    # Monetary snapshot in INR for CA quick review
    taxable_amount_inr = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    gst_amount_inr = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    tds_amount_inr = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    gross_amount_inr = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(max_length=30, blank=True)

    # GST compliance tracking
    gst_status = models.CharField(max_length=20, choices=GSTStatus.choices, default=GSTStatus.PENDING, db_index=True)
    gst_reference = models.CharField(max_length=100, blank=True, help_text="e.g., GSTR-1 Dec 2026 ARN")
    gst_completed_date = models.DateField(null=True, blank=True)

    # TDS compliance tracking
    tds_status = models.CharField(max_length=20, choices=TDSStatus.choices, default=TDSStatus.PENDING, db_index=True)
    tds_reference = models.CharField(max_length=100, blank=True, help_text="e.g., Challan CIN / Form 16A / 26AS")
    tds_completed_date = models.DateField(null=True, blank=True)

    notes = models.TextField(blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="updated_checklists"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-transaction_date", "-id"]

    def __str__(self):
        return f"{self.get_direction_display()} | {self.document_number} ({self.party_name})"

    @property
    def period_label(self):
        return f"{MONTH_MAP.get(self.period_month, self.period_month)} {self.period_year}"

    @property
    def is_fully_done(self) -> bool:
        gst_ok = self.gst_status in (self.GSTStatus.NOT_APPLICABLE, self.GSTStatus.FILED, self.GSTStatus.RECONCILED)
        tds_ok = self.tds_status in (
            self.TDSStatus.NOT_APPLICABLE,
            self.TDSStatus.DEPOSITED,
            self.TDSStatus.VERIFIED_26AS,
        )
        return gst_ok and tds_ok
