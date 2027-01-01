import calendar
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.utils import timezone

from apps.billing.models import Invoice, InvoiceItem, RecurringInvoiceSchedule
from apps.billing.services.tax import apply_document_totals
from apps.core.models import CompanySettings, DocumentSequence
from apps.core.services.exchange_rate import get_latest_rate_to_inr
from apps.core.services.numbering import next_document_number


def _apply_anchor_day(d: date, anchor_day: int | None) -> date:
    if not anchor_day:
        return d
    last_day = calendar.monthrange(d.year, d.month)[1]
    return d.replace(day=min(anchor_day, last_day))


def compute_next_run_date(
    current_date: date,
    frequency: str,
    interval_days: int | None = None,
    anchor_day: int | None = None,
) -> date:
    Freq = RecurringInvoiceSchedule.Frequency
    anchor = anchor_day or current_date.day
    if frequency == Freq.WEEKLY:
        return current_date + timedelta(days=7)
    if frequency == Freq.MONTHLY:
        return _apply_anchor_day(current_date + relativedelta(months=1), anchor)
    if frequency == Freq.QUARTERLY:
        return _apply_anchor_day(current_date + relativedelta(months=3), anchor)
    if frequency == Freq.HALF_YEARLY:
        return _apply_anchor_day(current_date + relativedelta(months=6), anchor)
    if frequency == Freq.YEARLY:
        return _apply_anchor_day(current_date + relativedelta(years=1), anchor)
    if frequency == Freq.CUSTOM_DAYS:
        days = max(1, int(interval_days or 30))
        return current_date + timedelta(days=days)
    return _apply_anchor_day(current_date + relativedelta(months=1), anchor)


@transaction.atomic
def generate_recurring_invoice(schedule: RecurringInvoiceSchedule, run_date: date | None = None) -> Invoice:
    """
    Idempotently generate a new Invoice from a RecurringInvoiceSchedule.
    If delivery_mode == SEND_EMAIL, marks invoice SENT and dispatches Celery email on commit.
    """
    schedule = (
        RecurringInvoiceSchedule.objects.select_for_update()
        .select_related("template_invoice", "template_invoice__client", "template_invoice__currency", "created_by")
        .get(pk=schedule.pk)
    )
    target_date = run_date or schedule.next_run_date

    # Idempotency check
    existing = Invoice.objects.filter(
        parent_recurring_schedule=schedule,
        scheduled_for_date=target_date,
    ).first()
    if existing:
        return existing

    tpl = schedule.template_invoice
    company = CompanySettings.load()
    fx_rate = get_latest_rate_to_inr(tpl.currency.code) if schedule.refresh_fx_rate else tpl.exchange_rate_to_inr

    is_send = schedule.delivery_mode == RecurringInvoiceSchedule.DeliveryMode.SEND_EMAIL
    new_inv = Invoice.objects.create(
        number=next_document_number(DocumentSequence.DocType.INVOICE, target_date),
        client=tpl.client,
        currency=tpl.currency,
        exchange_rate_to_inr=fx_rate,
        issue_date=target_date,
        due_date=target_date + timedelta(days=schedule.payment_terms_days),
        tax_type=tpl.tax_type,
        place_of_supply=tpl.place_of_supply,
        discount_amount=tpl.discount_amount,
        bank_account=tpl.bank_account,
        tds_rate=tpl.tds_rate,
        lut_number_snapshot=company.lut_number if tpl.tax_type == "EXPORT_ZERO" else "",
        notes=tpl.notes,
        terms=tpl.terms,
        status=Invoice.Status.SENT if is_send else Invoice.Status.DRAFT,
        sent_at=timezone.now() if is_send else None,
        parent_recurring_schedule=schedule,
        scheduled_for_date=target_date,
        created_by=schedule.created_by,
    )

    for idx, src in enumerate(tpl.items.all()):
        InvoiceItem.objects.create(
            invoice=new_inv,
            description=src.description,
            hsn_sac=src.hsn_sac,
            quantity=src.quantity,
            unit=src.unit,
            unit_price=src.unit_price,
            gst_rate=src.gst_rate,
            sort_order=idx,
        )
    apply_document_totals(new_inv, new_inv.items.all())
    new_inv.save()

    from apps.checklist.services import sync_checklist_for_invoice

    sync_checklist_for_invoice(new_inv)

    # Advance schedule
    schedule.occurrences_generated += 1
    schedule.last_run_at = timezone.now()
    next_dt = compute_next_run_date(target_date, schedule.frequency, schedule.interval_days, schedule.anchor_day)
    schedule.next_run_date = next_dt

    reached_max = schedule.max_occurrences and schedule.occurrences_generated >= schedule.max_occurrences
    past_end = schedule.end_date and next_dt > schedule.end_date
    if reached_max or past_end:
        schedule.status = RecurringInvoiceSchedule.Status.COMPLETED
    schedule.save()

    if is_send:
        inv_id = str(new_inv.pk)
        user_id = schedule.created_by_id

        def _queue_email():
            from django.conf import settings

            from apps.notifications.tasks import send_document_email_task

            pub_url = f"{settings.SITE_URL}/i/{inv_id}/"
            send_document_email_task.delay(
                doc_type="INVOICE",
                doc_id=inv_id,
                to_email=tpl.client.email,
                cc_emails=tpl.client.cc_emails,
                subject=f"Invoice {new_inv.number} from {company.company_name}",
                body=f"Please find attached Invoice {new_inv.number} due on {new_inv.due_date:%d %b %Y}.\n\nView or download online: {pub_url}",
                sent_by_id=user_id,
            )

        transaction.on_commit(_queue_email)

    return new_inv
