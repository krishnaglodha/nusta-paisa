import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum

from apps.clients.models import Client
from apps.core.models import CompanyBankAccount, Currency


class TaxType(models.TextChoices):
    CGST_SGST = "CGST_SGST", "CGST + SGST (Intra-State)"
    IGST = "IGST", "IGST (Inter-State / SEZ / Export w/ IGST)"
    EXPORT_ZERO = "EXPORT_ZERO", "Export — 0% GST (LUT)"


class DocumentBase(models.Model):
    number = models.CharField(max_length=40, unique=True, db_index=True)
    client = models.ForeignKey(Client, on_delete=models.PROTECT)
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    exchange_rate_to_inr = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal("1.000000"))

    issue_date = models.DateField(db_index=True)
    tax_type = models.CharField(max_length=20, choices=TaxType.choices, default=TaxType.CGST_SGST)
    place_of_supply = models.CharField(max_length=120, blank=True)

    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    taxable_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    cgst_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    sgst_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    igst_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    grand_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    grand_total_inr = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))

    notes = models.TextField(blank=True)
    terms = models.TextField(blank=True)
    bank_account = models.ForeignKey(
        CompanyBankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Leave blank to use default company bank account on PDF.",
    )
    sent_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class LineItemBase(models.Model):
    description = models.TextField()
    hsn_sac = models.CharField(max_length=20, default="998314")
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("1.00"))
    unit = models.CharField(max_length=30, default="Nos")
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("18.00"))

    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    cgst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    sgst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    igst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    cgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    sgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    igst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    line_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        abstract = True
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.description


class Quotation(DocumentBase):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SENT = "SENT", "Sent"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        EXPIRED = "EXPIRED", "Expired"
        CONVERTED = "CONVERTED", "Converted"

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    valid_until = models.DateField()

    class Meta:
        ordering = ["-issue_date", "-id"]

    def __str__(self):
        return f"{self.number} — {self.client}"


class QuotationItem(LineItemBase):
    quotation = models.ForeignKey(Quotation, on_delete=models.CASCADE, related_name="items")


class ProformaInvoice(DocumentBase):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SENT = "SENT", "Sent"
        PAID = "PAID", "Paid"
        CONVERTED = "CONVERTED", "Converted"
        CANCELLED = "CANCELLED", "Cancelled"

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    due_date = models.DateField()
    source_quotation = models.ForeignKey(
        Quotation, on_delete=models.SET_NULL, null=True, blank=True, related_name="proforma_invoices"
    )

    class Meta:
        ordering = ["-issue_date", "-id"]

    def __str__(self):
        return f"{self.number} — {self.client}"


class ProformaInvoiceItem(LineItemBase):
    proforma = models.ForeignKey(ProformaInvoice, on_delete=models.CASCADE, related_name="items")


class Invoice(DocumentBase):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SENT = "SENT", "Sent"
        PARTIALLY_PAID = "PARTIALLY_PAID", "Partially Paid"
        PAID = "PAID", "Paid"
        OVERDUE = "OVERDUE", "Overdue"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    due_date = models.DateField(db_index=True)
    source_quotation = models.ForeignKey(
        Quotation, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices"
    )
    source_proforma = models.ForeignKey(
        ProformaInvoice, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices"
    )

    # Recurring traceability & idempotency
    parent_recurring_schedule = models.ForeignKey(
        "RecurringInvoiceSchedule",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="generated_invoices",
    )
    scheduled_for_date = models.DateField(null=True, blank=True)

    # TDS Receivable tracking
    tds_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    tds_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    net_receivable = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    # Payment settlement summary
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    tds_deducted = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    balance_due = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    lut_number_snapshot = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["-issue_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["parent_recurring_schedule", "scheduled_for_date"],
                name="uniq_recurring_invoice_per_date",
                condition=models.Q(parent_recurring_schedule__isnull=False, scheduled_for_date__isnull=False),
            )
        ]

    def __str__(self):
        return f"{self.number} — {self.client}"

    @property
    def is_recurring_template(self) -> bool:
        return hasattr(self, "recurring_schedule")

    def recalculate_settlement(self, save=True):
        agg = self.payments.aggregate(
            paid=Sum("amount_received"),
            tds=Sum("tds_deducted"),
        )
        paid = agg["paid"] or Decimal("0.00")
        tds = agg["tds"] or Decimal("0.00")
        settled = paid + tds
        self.amount_paid = paid
        self.tds_deducted = tds
        self.balance_due = max(Decimal("0.00"), (self.grand_total or Decimal("0.00")) - settled)
        if self.status != self.Status.CANCELLED:
            if self.balance_due <= Decimal("0.00") and self.grand_total > Decimal("0.00"):
                self.status = self.Status.PAID
            elif settled > Decimal("0.00"):
                self.status = self.Status.PARTIALLY_PAID
        if save:
            self.save(update_fields=["amount_paid", "tds_deducted", "balance_due", "status", "updated_at"])


class InvoiceItem(LineItemBase):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")


class InvoicePayment(models.Model):
    class PaymentMode(models.TextChoices):
        NEFT = "NEFT", "NEFT"
        RTGS = "RTGS", "RTGS"
        IMPS = "IMPS", "IMPS"
        UPI = "UPI", "UPI"
        WIRE_SWIFT = "WIRE_SWIFT", "International Wire / SWIFT"
        CHEQUE = "CHEQUE", "Cheque"
        OTHER = "OTHER", "Other"

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="payments")
    payment_date = models.DateField(db_index=True)
    amount_received = models.DecimalField(max_digits=14, decimal_places=2)
    tds_deducted = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    amount_received_inr = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    payment_mode = models.CharField(max_length=20, choices=PaymentMode.choices, default=PaymentMode.NEFT)
    reference_number = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-payment_date", "-id"]

    def __str__(self):
        return f"{self.invoice.number} — {self.amount_received} ({self.payment_date})"

    def save(self, *args, **kwargs):
        rate = self.invoice.exchange_rate_to_inr or Decimal("1.000000")
        self.amount_received_inr = (self.amount_received * rate).quantize(Decimal("0.01"))
        super().save(*args, **kwargs)
        self.invoice.recalculate_settlement(save=True)

    def delete(self, *args, **kwargs):
        inv = self.invoice
        super().delete(*args, **kwargs)
        inv.recalculate_settlement(save=True)


class RecurringInvoiceSchedule(models.Model):
    class Frequency(models.TextChoices):
        WEEKLY = "WEEKLY", "Weekly"
        MONTHLY = "MONTHLY", "Monthly"
        QUARTERLY = "QUARTERLY", "Quarterly"
        HALF_YEARLY = "HALF_YEARLY", "Half-Yearly"
        YEARLY = "YEARLY", "Yearly"
        CUSTOM_DAYS = "CUSTOM_DAYS", "Custom Interval (Days)"

    class DeliveryMode(models.TextChoices):
        DRAFT = "DRAFT", "Create as Draft"
        SEND_EMAIL = "SEND_EMAIL", "Issue & Send Email Directly"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        PAUSED = "PAUSED", "Paused"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    template_invoice = models.OneToOneField(Invoice, on_delete=models.CASCADE, related_name="recurring_schedule")
    frequency = models.CharField(max_length=20, choices=Frequency.choices, default=Frequency.MONTHLY)
    interval_days = models.PositiveIntegerField(null=True, blank=True, help_text="Used when frequency is Custom Days")
    anchor_day = models.PositiveIntegerField(default=1, help_text="Day-of-month anchor for month-end rollovers")
    next_run_date = models.DateField(db_index=True)
    end_date = models.DateField(null=True, blank=True)
    max_occurrences = models.PositiveIntegerField(null=True, blank=True)
    occurrences_generated = models.PositiveIntegerField(default=0)
    delivery_mode = models.CharField(max_length=20, choices=DeliveryMode.choices, default=DeliveryMode.DRAFT)
    refresh_fx_rate = models.BooleanField(
        default=True, help_text="Fetch latest ExchangeRate-API rate for foreign-currency invoices on each cycle"
    )
    payment_terms_days = models.PositiveIntegerField(default=30)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["next_run_date", "id"]

    def __str__(self):
        return f"Recurring {self.template_invoice.number} ({self.get_frequency_display()})"
