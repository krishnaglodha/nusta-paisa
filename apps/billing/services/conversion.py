from datetime import date, timedelta

from django.db import transaction

from apps.billing.models import (
    Invoice,
    InvoiceItem,
    ProformaInvoice,
    ProformaInvoiceItem,
    Quotation,
)
from apps.billing.services.tax import apply_document_totals
from apps.core.models import CompanySettings, DocumentSequence
from apps.core.services.exchange_rate import get_latest_rate_to_inr
from apps.core.services.numbering import next_document_number


def _copy_items(source_items, target_model, target_fk_name: str, target_obj):
    for idx, src in enumerate(source_items):
        target_model.objects.create(
            **{target_fk_name: target_obj},
            description=src.description,
            hsn_sac=src.hsn_sac,
            quantity=src.quantity,
            unit=src.unit,
            unit_price=src.unit_price,
            gst_rate=src.gst_rate,
            sort_order=idx,
        )


@transaction.atomic
def convert_quotation_to_proforma(quotation: Quotation, user) -> ProformaInvoice:
    company = CompanySettings.load()
    today = date.today()
    terms_days = quotation.client.payment_terms_days or company.default_payment_terms_days
    pi = ProformaInvoice.objects.create(
        number=next_document_number(DocumentSequence.DocType.PROFORMA, today),
        client=quotation.client,
        currency=quotation.currency,
        exchange_rate_to_inr=get_latest_rate_to_inr(quotation.currency.code),
        issue_date=today,
        due_date=today + timedelta(days=terms_days),
        tax_type=quotation.tax_type,
        place_of_supply=quotation.place_of_supply,
        discount_amount=quotation.discount_amount,
        bank_account=quotation.bank_account,
        notes=quotation.notes,
        terms=quotation.terms or company.default_terms,
        source_quotation=quotation,
        created_by=user,
    )
    _copy_items(quotation.items.all(), ProformaInvoiceItem, "proforma", pi)
    apply_document_totals(pi, pi.items.all())
    pi.save()
    quotation.status = Quotation.Status.CONVERTED
    quotation.save(update_fields=["status", "updated_at"])
    return pi


@transaction.atomic
def convert_proforma_to_invoice(proforma: ProformaInvoice, user) -> Invoice:
    company = CompanySettings.load()
    today = date.today()
    terms_days = proforma.client.payment_terms_days or company.default_payment_terms_days
    inv = Invoice.objects.create(
        number=next_document_number(DocumentSequence.DocType.INVOICE, today),
        client=proforma.client,
        currency=proforma.currency,
        exchange_rate_to_inr=get_latest_rate_to_inr(proforma.currency.code),
        issue_date=today,
        due_date=today + timedelta(days=terms_days),
        tax_type=proforma.tax_type,
        place_of_supply=proforma.place_of_supply,
        discount_amount=proforma.discount_amount,
        bank_account=proforma.bank_account,
        tds_rate=proforma.client.default_tds_rate,
        lut_number_snapshot=company.lut_number if proforma.tax_type == "EXPORT_ZERO" else "",
        notes=proforma.notes,
        terms=proforma.terms or company.default_terms,
        source_quotation=proforma.source_quotation,
        source_proforma=proforma,
        created_by=user,
    )
    _copy_items(proforma.items.all(), InvoiceItem, "invoice", inv)
    apply_document_totals(inv, inv.items.all())
    inv.save()
    proforma.status = ProformaInvoice.Status.CONVERTED
    proforma.save(update_fields=["status", "updated_at"])
    from apps.checklist.services import sync_checklist_for_invoice

    sync_checklist_for_invoice(inv)
    return inv


@transaction.atomic
def convert_quotation_to_invoice(quotation: Quotation, user) -> Invoice:
    company = CompanySettings.load()
    today = date.today()
    terms_days = quotation.client.payment_terms_days or company.default_payment_terms_days
    inv = Invoice.objects.create(
        number=next_document_number(DocumentSequence.DocType.INVOICE, today),
        client=quotation.client,
        currency=quotation.currency,
        exchange_rate_to_inr=get_latest_rate_to_inr(quotation.currency.code),
        issue_date=today,
        due_date=today + timedelta(days=terms_days),
        tax_type=quotation.tax_type,
        place_of_supply=quotation.place_of_supply,
        discount_amount=quotation.discount_amount,
        bank_account=quotation.bank_account,
        tds_rate=quotation.client.default_tds_rate,
        lut_number_snapshot=company.lut_number if quotation.tax_type == "EXPORT_ZERO" else "",
        notes=quotation.notes,
        terms=quotation.terms or company.default_terms,
        source_quotation=quotation,
        created_by=user,
    )
    _copy_items(quotation.items.all(), InvoiceItem, "invoice", inv)
    apply_document_totals(inv, inv.items.all())
    inv.save()
    quotation.status = Quotation.Status.CONVERTED
    quotation.save(update_fields=["status", "updated_at"])
    from apps.checklist.services import sync_checklist_for_invoice

    sync_checklist_for_invoice(inv)
    return inv
