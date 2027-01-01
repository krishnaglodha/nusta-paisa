import os
from datetime import date

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.constants import MONTH_CHOICES, MONTH_MAP
from apps.core.services.numbering import get_indian_fy

ALLOWED_EXTENSIONS = {".pdf", ".csv", ".xlsx", ".xls", ".zip", ".png", ".jpg", ".jpeg"}


def validate_document_file(value):
    ext = os.path.splitext(value.name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}.")
    if value.size > 20 * 1024 * 1024:
        raise ValidationError("File size must not exceed 20 MB.")


def doc_upload_path(instance, filename):
    return f"finance_docs/{instance.statement_year}/{instance.statement_month:02d}/{filename}"


class FinanceDocument(models.Model):
    class Category(models.TextChoices):
        BANK_STATEMENT = "BANK_STATEMENT", "Monthly Bank Statement"
        GST_RETURN = "GST_RETURN", "GST Return / Filing"
        TDS_CHALLAN = "TDS_CHALLAN", "TDS Challan / 26Q / 16A"
        LUT = "LUT", "LUT / Export Docs"
        AUDIT = "AUDIT", "Audit / Balance Sheet"
        OTHER = "OTHER", "Other Finance Document"

    title = models.CharField(max_length=200)
    category = models.CharField(
        max_length=25, choices=Category.choices, default=Category.BANK_STATEMENT, db_index=True
    )
    bank_account_label = models.CharField(max_length=150, blank=True, help_text="e.g., HDFC Current A/C ****5678")
    statement_month = models.PositiveSmallIntegerField(choices=MONTH_CHOICES, default=1)
    statement_year = models.PositiveSmallIntegerField(default=2027)
    financial_year = models.CharField(max_length=9, blank=True, db_index=True)
    file = models.FileField(upload_to=doc_upload_path, validators=[validate_document_file])
    description = models.TextField(blank=True)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="uploaded_documents"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-statement_year", "-statement_month", "-created_at"]

    def __str__(self):
        return f"{self.title} ({self.period_label})"

    @property
    def period_label(self):
        return f"{MONTH_MAP.get(self.statement_month, self.statement_month)} {self.statement_year}"

    @property
    def filename(self):
        return os.path.basename(self.file.name) if self.file else ""

    def save(self, *args, **kwargs):
        if not self.financial_year:
            ref = date(int(self.statement_year), int(self.statement_month), 1)
            self.financial_year = get_indian_fy(ref)
        super().save(*args, **kwargs)
