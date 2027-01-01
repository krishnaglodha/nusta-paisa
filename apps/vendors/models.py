from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import models

from apps.core.constants import INDIAN_STATE_CHOICES
from apps.core.models import Currency

TWO_DP = Decimal("0.01")


def _q2(val) -> Decimal:
    return Decimal(str(val or 0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


class Vendor(models.Model):
    class Category(models.TextChoices):
        CLOUD_SAAS = "CLOUD_SAAS", "Cloud / SaaS"
        CONTRACTOR = "CONTRACTOR", "Contractor / Freelancer"
        LEGAL_CA = "LEGAL_CA", "Legal / CA / Compliance"
        OFFICE = "OFFICE", "Office / Rent / Utilities"
        MARKETING = "MARKETING", "Marketing / Sales"
        OTHER = "OTHER", "Other"

    class TDSSection(models.TextChoices):
        NONE = "NONE", "Not Applicable"
        S194J = "194J", "194J — Professional / Technical Services (10% / 2%)"
        S194C = "194C", "194C — Contractors (1% / 2%)"
        S194I = "194I", "194I — Rent (2% / 10%)"
        S194H = "194H", "194H — Commission / Brokerage (5%)"

    name = models.CharField(max_length=180)
    company_name = models.CharField(max_length=200, blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)
    state_code = models.CharField(max_length=2, choices=INDIAN_STATE_CHOICES, blank=True)
    gstin = models.CharField(max_length=15, blank=True)
    pan = models.CharField(max_length=10, blank=True)
    category = models.CharField(max_length=30, choices=Category.choices, default=Category.OTHER)

    default_tds_section = models.CharField(max_length=10, choices=TDSSection.choices, default=TDSSection.NONE)
    default_tds_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))

    bank_name = models.CharField(max_length=150, blank=True)
    account_number = models.CharField(max_length=60, blank=True)
    ifsc_code = models.CharField(max_length=20, blank=True)
    upi_id = models.CharField(max_length=100, blank=True)

    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_vendors")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.company_name or self.name


class VendorPayment(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PARTIALLY_PAID = "PARTIALLY_PAID", "Partially Paid"
        PAID = "PAID", "Paid"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentMode(models.TextChoices):
        NEFT = "NEFT", "NEFT"
        RTGS = "RTGS", "RTGS"
        IMPS = "IMPS", "IMPS"
        UPI = "UPI", "UPI"
        CARD = "CARD", "Corporate Card"
        WIRE_SWIFT = "WIRE_SWIFT", "International Wire"
        OTHER = "OTHER", "Other"

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="payments")
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vendor_payments",
        help_text="Optional: tag which client this vendor expense is for.",
    )
    bill_number = models.CharField(max_length=80)
    bill_date = models.DateField(db_index=True)
    payment_date = models.DateField(null=True, blank=True, db_index=True)

    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    exchange_rate_to_inr = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal("1.000000"))

    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    cgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    sgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    igst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    total_bill_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    total_bill_inr = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))

    tds_section = models.CharField(max_length=10, choices=Vendor.TDSSection.choices, default=Vendor.TDSSection.NONE)
    tds_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    tds_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    net_payable = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    payment_mode = models.CharField(max_length=20, choices=PaymentMode.choices, default=PaymentMode.NEFT)
    reference_number = models.CharField(max_length=120, blank=True)
    attachment = models.FileField(upload_to="vendors/bills/%Y/%m/", blank=True, null=True)
    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-bill_date", "-id"]

    def __str__(self):
        return f"{self.vendor} — {self.bill_number}"

    @property
    def gst_itc_total(self) -> Decimal:
        return _q2(self.cgst_amount + self.sgst_amount + self.igst_amount)

    def save(self, *args, **kwargs):
        taxable = _q2(self.taxable_amount)
        cgst = _q2(self.cgst_amount)
        sgst = _q2(self.sgst_amount)
        igst = _q2(self.igst_amount)
        self.total_bill_amount = _q2(taxable + cgst + sgst + igst)
        fx = Decimal(str(self.exchange_rate_to_inr or 1))
        self.total_bill_inr = _q2(self.total_bill_amount * fx)
        self.tds_amount = _q2(taxable * Decimal(str(self.tds_rate or 0)) / Decimal("100"))
        self.net_payable = _q2(self.total_bill_amount - self.tds_amount)
        if self.status == self.Status.PAID and (self.amount_paid is None or self.amount_paid == 0):
            self.amount_paid = self.net_payable
        super().save(*args, **kwargs)
