import base64

import requests
from django.conf import settings
from django.utils import timezone

from apps.core.models import CompanySettings
from apps.notifications.models import EmailLog


def send_email_with_log(
    *,
    email_type: str,
    to_email: str,
    subject: str,
    body_text: str,
    body_html: str | None = None,
    cc_emails: str = "",
    attachment: tuple[str, bytes, str] | None = None,
    document_number: str = "",
    reminder_key: str = "",
    sent_by_id: int | None = None,
) -> EmailLog:
    """Send transactional email via Brevo v3 API (https://api.brevo.com/v3/smtp/email)."""
    company = CompanySettings.load()
    log = EmailLog.objects.create(
        email_type=email_type,
        recipient=to_email,
        cc=cc_emails,
        subject=subject,
        document_number=document_number,
        reminder_key=reminder_key,
        status=EmailLog.Status.QUEUED,
        sent_by_id=sent_by_id,
    )

    api_key = (getattr(settings, "BREVO_API_KEY", "") or "").strip()
    api_url = getattr(settings, "BREVO_API_URL", "https://api.brevo.com/v3/smtp/email")

    if not company.brevo_enabled:
        log.status = EmailLog.Status.FAILED
        log.error_message = "Brevo email sending is disabled in Company Settings."
        log.save(update_fields=["status", "error_message"])
        return log

    if not api_key:
        log.status = EmailLog.Status.FAILED
        log.error_message = "BREVO_API_KEY is not configured in .env."
        log.save(update_fields=["status", "error_message"])
        return log

    sender_email = company.brevo_sender_email or company.email or settings.DEFAULT_FROM_EMAIL
    sender_name = company.brevo_sender_name or company.company_name

    payload: dict = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to_email}],
        "subject": subject,
        "textContent": body_text,
    }
    if body_html:
        payload["htmlContent"] = body_html

    cc_list = [c.strip() for c in (cc_emails or "").split(",") if c.strip()]
    if cc_list:
        payload["cc"] = [{"email": email} for email in cc_list]

    if attachment:
        filename, content, _mimetype = attachment
        payload["attachment"] = [
            {
                "name": filename,
                "content": base64.b64encode(content).decode("ascii"),
            }
        ]

    try:
        resp = requests.post(
            api_url,
            json=payload,
            headers={
                "api-key": api_key,
                "accept": "application/json",
                "content-type": "application/json",
            },
            timeout=20,
        )
        if 200 <= resp.status_code < 300:
            log.status = EmailLog.Status.SENT
            log.sent_at = timezone.now()
            log.save(update_fields=["status", "sent_at"])
        else:
            log.status = EmailLog.Status.FAILED
            log.error_message = f"Brevo API {resp.status_code}: {resp.text[:500]}"
            log.save(update_fields=["status", "error_message"])
    except requests.RequestException as exc:
        log.status = EmailLog.Status.FAILED
        log.error_message = f"Brevo request failed: {exc}"
        log.save(update_fields=["status", "error_message"])

    return log
