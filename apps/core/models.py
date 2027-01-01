from decimal import Decimal

from django.core.validators import RegexValidator
from django.db import models

from .constants import INDIAN_STATE_CHOICES, INDIAN_STATE_MAP

hex_color_validator = RegexValidator(
    regex=r"^#[0-9A-Fa-f]{6}$",
    message="Enter a valid 6-digit hex color code (e.g., #39C5C7).",
)


class CompanySettings(models.Model):
    # Identity
    company_name = models.CharField(max_length=200, default="Rotten Grapes Private Limited")
    legal_name = models.CharField(max_length=200, blank=True, default="Rotten Grapes Private Limited")
    logo = models.ImageField(upload_to="company/logos/", blank=True, null=True)
    signature = models.ImageField(
        upload_to="company/signatures/",
        blank=True,
        null=True,
        help_text="Transparent PNG/JPG signature shown on PDFs.",
    )
    signatory_name = models.CharField(
        max_length=120,
        blank=True,
        help_text="Printed below the signature image (e.g., Krishna Glodha, Director).",
    )
    email = models.EmailField(default="accounts@nustapaisa.local")
    phone = models.CharField(max_length=40, blank=True)
    website = models.URLField(blank=True)

    # Address & Indian Tax
    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, default="Pune")
    state_code = models.CharField(max_length=2, choices=INDIAN_STATE_CHOICES, default="27")
    pincode = models.CharField(max_length=12, blank=True)
    country = models.CharField(max_length=80, default="India")
    gstin = models.CharField(max_length=15, blank=True)
    pan = models.CharField(max_length=10, blank=True)
    cin = models.CharField(max_length=25, blank=True)
    lut_number = models.CharField(max_length=60, blank=True, help_text="LUT/Bond number for zero-rated exports")
    lut_valid_until = models.DateField(null=True, blank=True)

    # Branding for Invoices & UI
    primary_color = models.CharField(max_length=7, default="#39C5C7", validators=[hex_color_validator])
    secondary_color = models.CharField(max_length=7, default="#CBC42B", validators=[hex_color_validator])
    invoice_footer_note = models.TextField(
        blank=True,
        default="Thank you for your business. This is a computer-generated document and requires no signature.",
    )
    bottom_marketing = models.TextField(
        blank=True,
        verbose_name="Bottom Marketing (Rich Text)",
        help_text="Displayed at the bottom of PDF documents and outgoing emails.",
    )
    default_terms = models.TextField(
        blank=True,
        default="Payment is due within the specified due date. Late payments may attract interest as per agreed terms.",
    )
    default_payment_terms_days = models.PositiveIntegerField(default=30)
    default_gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("18.00"))
    default_sac_code = models.CharField(max_length=10, default="998314")

    # Document Prefixes
    quotation_prefix = models.CharField(max_length=10, default="QT")
    proforma_prefix = models.CharField(max_length=10, default="PI")
    invoice_prefix = models.CharField(max_length=10, default="INV")

    # Company Bank Details
    bank_name = models.CharField(max_length=150, blank=True)
    account_holder_name = models.CharField(max_length=150, blank=True)
    account_number = models.CharField(max_length=60, blank=True)
    ifsc_code = models.CharField(max_length=20, blank=True)
    branch = models.CharField(max_length=150, blank=True)
    swift_code = models.CharField(max_length=20, blank=True)
    upi_id = models.CharField(max_length=100, blank=True)

    # Brevo Transactional Email Configuration (API key lives in .env as BREVO_API_KEY)
    brevo_enabled = models.BooleanField(default=True)
    brevo_sender_email = models.EmailField(
        blank=True,
        help_text="Verified sender email in Brevo (defaults to Company Email if blank).",
    )
    brevo_sender_name = models.CharField(
        max_length=120,
        blank=True,
        help_text="Display name for outgoing emails (defaults to Company Name if blank).",
    )

    # Automated Payment Reminders
    reminders_enabled = models.BooleanField(default=True)
    remind_days_before_due = models.PositiveIntegerField(default=3)
    remind_on_due_date = models.BooleanField(default=True)
    remind_days_after_due = models.CharField(
        max_length=80,
        default="3,7,15,30",
        help_text="Comma-separated overdue day milestones (e.g., 3,7,15,30)",
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Company Settings"
        verbose_name_plural = "Company Settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.company_name

    @property
    def state_name(self):
        return INDIAN_STATE_MAP.get(self.state_code, self.state_code)

    @property
    def default_bank_account(self):
        return (
            self.bank_accounts.filter(is_active=True, is_default=True).first()
            or self.bank_accounts.filter(is_active=True).first()
        )

    @property
    def overdue_milestone_days(self) -> list[int]:
        days = []
        for part in (self.remind_days_after_due or "").split(","):
            part = part.strip()
            if part.isdigit():
                days.append(int(part))
        return sorted(set(days))


class CompanyBankAccount(models.Model):
    company = models.ForeignKey(
        CompanySettings,
        on_delete=models.CASCADE,
        related_name="bank_accounts",
        default=1,
    )
    label = models.CharField(max_length=120, help_text="e.g., HDFC Current (INR) or ICICI EEFC (USD)")
    bank_name = models.CharField(max_length=150)
    account_holder_name = models.CharField(max_length=150)
    account_number = models.CharField(max_length=60)
    ifsc_code = models.CharField(max_length=20, blank=True)
    branch = models.CharField(max_length=150, blank=True)
    swift_code = models.CharField(max_length=20, blank=True)
    iban = models.CharField(max_length=40, blank=True)
    upi_id = models.CharField(max_length=100, blank=True)
    currency = models.ForeignKey(
        "core.Currency",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_bank_accounts",
    )
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-is_active", "label", "id"]
        verbose_name = "Company Bank Account"
        verbose_name_plural = "Company Bank Accounts"

    def __str__(self):
        suffix = f" ({self.currency.code})" if self.currency else ""
        return f"{self.label} — {self.bank_name}{suffix}"

    def save(self, *args, **kwargs):
        if not self.company_id:
            self.company_id = 1
        has_other_default = (
            CompanyBankAccount.objects.filter(company_id=self.company_id, is_default=True).exclude(pk=self.pk).exists()
        )
        if not has_other_default and self.is_active:
            self.is_default = True
        super().save(*args, **kwargs)
        if self.is_default:
            CompanyBankAccount.objects.filter(company_id=self.company_id, is_default=True).exclude(pk=self.pk).update(
                is_default=False
            )


class Currency(models.Model):
    code = models.CharField(max_length=3, unique=True)
    name = models.CharField(max_length=60)
    symbol = models.CharField(max_length=8, default="$")
    is_base = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    fallback_rate_to_inr = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal("1.000000"))

    class Meta:
        ordering = ["-is_base", "code"]
        verbose_name_plural = "Currencies"

    def __str__(self):
        return f"{self.code} ({self.symbol})"

    @property
    def latest_rate_to_inr(self) -> Decimal:
        if self.code.upper() == "INR":
            return Decimal("1.000000")
        latest = self.exchange_rates.order_by("-fetched_at", "-id").first()
        return latest.rate_to_inr if latest else self.fallback_rate_to_inr

    @property
    def latest_rate_obj(self):
        return self.exchange_rates.order_by("-fetched_at", "-id").first()


class ExchangeRate(models.Model):
    currency = models.ForeignKey(Currency, on_delete=models.CASCADE, related_name="exchange_rates")
    base_currency = models.CharField(max_length=3, default="USD")
    rate_from_base = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal("1.000000"))
    rate_to_inr = models.DecimalField(max_digits=18, decimal_places=6)
    source = models.CharField(max_length=40, default="exchangerate-api")
    api_updated_at = models.CharField(max_length=80, blank=True)
    fetched_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-fetched_at", "-id"]

    def __str__(self):
        return f"1 {self.currency.code} = ₹{self.rate_to_inr} ({self.fetched_at:%Y-%m-%d})"


class DocumentSequence(models.Model):
    class DocType(models.TextChoices):
        QUOTATION = "QT", "Quotation"
        PROFORMA = "PI", "Proforma Invoice"
        INVOICE = "INV", "Tax Invoice"

    doc_type = models.CharField(max_length=10, choices=DocType.choices)
    financial_year = models.CharField(max_length=9)  # e.g., 2026-27
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("doc_type", "financial_year")
        ordering = ["-financial_year", "doc_type"]

    def __str__(self):
        return f"{self.doc_type}/{self.financial_year} -> {self.last_number}"
