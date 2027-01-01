import logging
from datetime import date

from celery import shared_task
from django.conf import settings
from django.template.loader import render_to_string
from django.utils.html import strip_tags

from apps.billing.models import Invoice, ProformaInvoice, Quotation, RecurringInvoiceSchedule
from apps.billing.services.pdf import render_document_pdf
from apps.billing.services.recurring import generate_recurring_invoice
from apps.core.models import CompanySettings
from apps.core.services.exchange_rate import fetch_and_store_rates
from apps.notifications.models import EmailLog
from apps.notifications.services.mailer import send_email_with_log

logger = logging.getLogger(__name__)


@shared_task
def send_document_email_task(
    doc_type: str,
    doc_id: str | int,
    to_email: str,
    cc_emails: str,
    subject: str,
    body: str,
    sent_by_id: int | None = None,
):
    model_map = {
        "QUOTATION": (Quotation, "quotation"),
        "PROFORMA": (ProformaInvoice, "proforma"),
        "INVOICE": (Invoice, "invoice"),
    }
    model, kind = model_map[doc_type]
    doc = model.objects.select_related("client", "currency").get(pk=doc_id)
    pdf_bytes = render_document_pdf(doc, kind)
    company = CompanySettings.load()
    html_body = render_to_string(
        "emails/document_email.html",
        {"company": company, "doc": doc, "body": body, "subject": subject},
    )
    text_body = body
    if company.bottom_marketing:
        text_body = f"{body}\n\n---\n{strip_tags(company.bottom_marketing).strip()}"
    log = send_email_with_log(
        email_type=doc_type,
        to_email=to_email,
        cc_emails=cc_emails,
        subject=subject,
        body_text=text_body,
        body_html=html_body,
        attachment=(f"{doc.number.replace('/', '_')}.pdf", pdf_bytes, "application/pdf"),
        document_number=doc.number,
        sent_by_id=sent_by_id,
    )
    return {"log_id": log.pk, "status": log.status}


@shared_task
def send_user_invite_email_task(user_id: int, invite_url: str, invited_by_id: int | None = None):
    from apps.accounts.models import User

    user = User.objects.get(pk=user_id)
    company = CompanySettings.load()
    subject = f"You're invited to {company.company_name} (nusta-paisa)"
    body = (
        f"Hello {user.first_name or user.username},\n\n"
        f"You have been invited to join {company.company_name}'s billing & finance workspace "
        f"with the role: {user.get_role_display()}.\n\n"
        f"Your username is: {user.username}\n\n"
        f"Click the link below to set your password and get started:\n{invite_url}\n\n"
        f"If you did not expect this invitation, you can safely ignore this email."
    )
    html_body = render_to_string(
        "emails/document_email.html",
        {"company": company, "doc": None, "body": body, "subject": subject},
    )
    log = send_email_with_log(
        email_type=EmailLog.EmailType.INVITE,
        to_email=user.email,
        subject=subject,
        body_text=body,
        body_html=html_body,
        sent_by_id=invited_by_id,
    )
    return {"log_id": log.pk, "status": log.status, "error": log.error_message}


@shared_task
def send_test_email_task(to_email: str, sent_by_id: int | None = None):
    company = CompanySettings.load()
    log = send_email_with_log(
        email_type=EmailLog.EmailType.TEST,
        to_email=to_email,
        subject=f"Brevo Email Test — {company.company_name}",
        body_text=f"Your Brevo transactional email setup for {company.company_name} is working correctly!",
        sent_by_id=sent_by_id,
    )
    return {"log_id": log.pk, "status": log.status, "error": log.error_message}


@shared_task
def sync_exchange_rates_task():
    try:
        result = fetch_and_store_rates()
        logger.info("Synced FX rates: %s", result)
        return result
    except Exception as exc:
        logger.exception("Exchange rate sync failed: %s", exc)
        return {"error": str(exc)}


@shared_task
def process_recurring_invoices_task():
    today = date.today()
    due_schedules = RecurringInvoiceSchedule.objects.filter(
        status=RecurringInvoiceSchedule.Status.ACTIVE,
        next_run_date__lte=today,
    )
    generated = []
    errors = []
    for sched in due_schedules:
        try:
            inv = generate_recurring_invoice(sched)
            generated.append(inv.number)
        except Exception as exc:
            logger.exception("Failed recurring schedule %s: %s", sched.pk, exc)
            errors.append({"schedule_id": sched.pk, "error": str(exc)})
    return {"generated": generated, "errors": errors}


@shared_task
def mark_overdue_invoices_task():
    today = date.today()
    updated = Invoice.objects.filter(
        status__in=[Invoice.Status.SENT, Invoice.Status.PARTIALLY_PAID],
        due_date__lt=today,
        balance_due__gt=0,
    ).update(status=Invoice.Status.OVERDUE)
    return {"marked_overdue": updated}


@shared_task
def send_payment_reminders_task(today: date | None = None):
    company = CompanySettings.load()
    if not company.reminders_enabled:
        return {"skipped": "reminders disabled"}

    today = today or date.today()
    candidates = Invoice.objects.select_related("client", "currency").filter(
        status__in=[Invoice.Status.SENT, Invoice.Status.PARTIALLY_PAID, Invoice.Status.OVERDUE],
        balance_due__gt=0,
    )
    sent_count = 0
    overdue_milestones = set(company.overdue_milestone_days)

    for inv in candidates:
        delta_days = (inv.due_date - today).days  # positive = before due, negative = overdue
        reminder_key = None
        label = ""

        if company.remind_days_before_due and delta_days == company.remind_days_before_due:
            reminder_key = f"INV-{inv.pk}:before-{delta_days}:{inv.due_date}"
            label = f"is due in {delta_days} day(s) on {inv.due_date:%d %b %Y}"
        elif company.remind_on_due_date and delta_days == 0:
            reminder_key = f"INV-{inv.pk}:due-today:{inv.due_date}"
            label = f"is due today ({inv.due_date:%d %b %Y})"
        elif delta_days < 0 and abs(delta_days) in overdue_milestones:
            overdue_days = abs(delta_days)
            reminder_key = f"INV-{inv.pk}:overdue-{overdue_days}:{inv.due_date}"
            label = f"is overdue by {overdue_days} day(s) (due {inv.due_date:%d %b %Y})"

        if not reminder_key:
            continue
        if EmailLog.objects.filter(reminder_key=reminder_key, status=EmailLog.Status.SENT).exists():
            continue

        subject = f"Payment Reminder: Invoice {inv.number} ({inv.currency.symbol}{inv.balance_due})"
        pub_url = f"{settings.SITE_URL}/i/{inv.pk}/"
        body = (
            f"Dear {inv.client.contact_person or inv.client.name},\n\n"
            f"This is a gentle reminder that Invoice {inv.number} with balance due "
            f"{inv.currency.symbol}{inv.balance_due} {label}.\n\n"
            f"View or download online: {pub_url}\n\n"
            f"If payment has already been made, please ignore this email.\n\n"
            f"Best regards,\n{company.company_name}"
        )
        pdf_bytes = render_document_pdf(inv, "invoice")
        html_body = render_to_string(
            "emails/document_email.html",
            {"company": company, "doc": inv, "body": body, "subject": subject},
        )
        text_body = (
            f"{body}\n\n---\n{strip_tags(company.bottom_marketing).strip()}" if company.bottom_marketing else body
        )
        send_email_with_log(
            email_type=EmailLog.EmailType.REMINDER,
            to_email=inv.client.email,
            cc_emails=inv.client.cc_emails,
            subject=subject,
            body_text=text_body,
            body_html=html_body,
            attachment=(f"{inv.number.replace('/', '_')}.pdf", pdf_bytes, "application/pdf"),
            document_number=inv.number,
            reminder_key=reminder_key,
        )
        sent_count += 1

    return {"reminders_sent": sent_count}
