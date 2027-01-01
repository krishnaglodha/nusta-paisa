import re
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.constants import INDIAN_STATE_CHOICES, INDIAN_STATE_MAP
from apps.core.models import CompanyBankAccount, Currency

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")


class Client(models.Model):
    class GSTTreatment(models.TextChoices):
        REGISTERED_REGULAR = "REGISTERED_REGULAR", "Registered Business — Regular"
        REGISTERED_COMPOSITION = "REGISTERED_COMPOSITION", "Registered Business — Composition"
        UNREGISTERED = "UNREGISTERED", "Unregistered Business / Individual"
        SEZ = "SEZ", "SEZ (Special Economic Zone)"
        EXPORT_LUT = "EXPORT_LUT", "Export — Zero Rated (LUT)"
        EXPORT_IGST = "EXPORT_IGST", "Export — With IGST"

    name = models.CharField(max_length=180)
    company_name = models.CharField(max_length=200, blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    cc_emails = models.CharField(max_length=300, blank=True, help_text="Comma-separated CC email addresses")
    phone = models.CharField(max_length=40, blank=True)

    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state_code = models.CharField(max_length=2, choices=INDIAN_STATE_CHOICES, blank=True)
    pincode = models.CharField(max_length=16, blank=True)
    country = models.CharField(max_length=80, default="India")

    currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="clients")
    default_bank_account = models.ForeignKey(
        CompanyBankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="clients",
        verbose_name="Receiving Bank Account",
        help_text="Leave blank to use the company default bank account.",
    )
    gst_treatment = models.CharField(
        max_length=30,
        choices=GSTTreatment.choices,
        default=GSTTreatment.REGISTERED_REGULAR,
    )
    gstin = models.CharField(max_length=15, blank=True)
    pan = models.CharField(max_length=10, blank=True)
    default_tds_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Expected TDS % deducted by this client (e.g., 10.00 for 194J)",
    )
    payment_terms_days = models.PositiveIntegerField(null=True, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_clients",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.company_name or self.name

    @property
    def state_name(self):
        return INDIAN_STATE_MAP.get(self.state_code, "")

    @property
    def place_of_supply_label(self):
        if self.gst_treatment == self.GSTTreatment.EXPORT_LUT:
            return "Export (LUT)"
        if self.gst_treatment == self.GSTTreatment.EXPORT_IGST:
            return f"Export ({self.country})"
        if self.state_code:
            return f"{self.state_code} - {self.state_name}"
        return self.country

    @property
    def cc_email_list(self) -> list[str]:
        return [e.strip() for e in (self.cc_emails or "").split(",") if e.strip()]

    def clean(self):
        super().clean()
        self.gstin = (self.gstin or "").strip().upper()
        self.pan = (self.pan or "").strip().upper()
        if self.gst_treatment in (
            self.GSTTreatment.REGISTERED_REGULAR,
            self.GSTTreatment.REGISTERED_COMPOSITION,
            self.GSTTreatment.SEZ,
        ):
            if not self.gstin:
                raise ValidationError({"gstin": "GSTIN is required for registered/SEZ clients."})
            if not GSTIN_RE.match(self.gstin):
                raise ValidationError({"gstin": "Enter a valid 15-character GSTIN (e.g., 27AABCN1234F1Z5)."})
            if not self.state_code and self.country.lower() == "india":
                raise ValidationError({"state_code": "Select the state for Indian clients."})
        elif self.gst_treatment == self.GSTTreatment.UNREGISTERED and self.country.lower() == "india":
            if not self.state_code:
                raise ValidationError({"state_code": "State is required to calculate CGST/SGST vs IGST."})
