from django.conf import settings
from django.db import models


class EmailLog(models.Model):
    class EmailType(models.TextChoices):
        QUOTATION = "QUOTATION", "Quotation"
        PROFORMA = "PROFORMA", "Proforma Invoice"
        INVOICE = "INVOICE", "Tax Invoice"
        REMINDER = "REMINDER", "Payment Reminder"
        INVITE = "INVITE", "User Invite"
        TEST = "TEST", "Brevo Test"

    class Status(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"

    email_type = models.CharField(max_length=20, choices=EmailType.choices)
    recipient = models.EmailField()
    cc = models.CharField(max_length=400, blank=True)
    subject = models.CharField(max_length=300)
    document_number = models.CharField(max_length=60, blank=True)
    reminder_key = models.CharField(
        max_length=120,
        blank=True,
        db_index=True,
        help_text="Idempotency key for automated payment reminders (e.g., INV-12:overdue-7)",
    )
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.QUEUED, db_index=True)
    error_message = models.TextField(blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email_type} → {self.recipient} ({self.status})"
