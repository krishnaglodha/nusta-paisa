from decimal import ROUND_HALF_UP, Decimal

from apps.billing.models import Invoice
from apps.core.services.numbering import get_indian_fy
from apps.vendors.models import VendorPayment

from .models import ChecklistItem


def _q2(val) -> Decimal:
    return Decimal(str(val or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def sync_checklist_for_invoice(invoice: Invoice) -> ChecklistItem | None:
    if invoice.status == Invoice.Status.CANCELLED:
        ChecklistItem.objects.filter(invoice=invoice).delete()
        return None
    if invoice.status == Invoice.Status.DRAFT:
        # Track once issued or has payment
        if not invoice.payments.exists():
            return None

    fx = invoice.exchange_rate_to_inr or Decimal("1.000000")
    taxable_inr = _q2(invoice.taxable_total * fx)
    gst_inr = _q2(invoice.tax_total * fx)
    # Use actual TDS deducted if any payment recorded, otherwise expected TDS receivable
    effective_tds = invoice.tds_deducted if invoice.tds_deducted > 0 else invoice.tds_amount
    tds_inr = _q2(effective_tds * fx)
    gross_inr = _q2(invoice.grand_total * fx)
    ref_date = invoice.issue_date

    defaults = {
        "direction": ChecklistItem.Direction.RECEIVABLE,
        "party_name": str(invoice.client),
        "party_gstin": invoice.client.gstin or "",
        "document_number": invoice.number,
        "transaction_date": ref_date,
        "financial_year": get_indian_fy(ref_date),
        "period_month": ref_date.month,
        "period_year": ref_date.year,
        "taxable_amount_inr": taxable_inr,
        "gst_amount_inr": gst_inr,
        "tds_amount_inr": tds_inr,
        "gross_amount_inr": gross_inr,
        "payment_status": invoice.get_status_display(),
    }

    item = ChecklistItem.objects.filter(invoice=invoice).first()
    if item:
        for k, v in defaults.items():
            setattr(item, k, v)
        if gst_inr > 0 and item.gst_status == ChecklistItem.GSTStatus.NOT_APPLICABLE:
            item.gst_status = ChecklistItem.GSTStatus.PENDING
        if tds_inr > 0 and item.tds_status == ChecklistItem.TDSStatus.NOT_APPLICABLE:
            item.tds_status = ChecklistItem.TDSStatus.PENDING
        item.save()
        return item

    return ChecklistItem.objects.create(
        invoice=invoice,
        gst_status=ChecklistItem.GSTStatus.PENDING if gst_inr > 0 else ChecklistItem.GSTStatus.NOT_APPLICABLE,
        tds_status=ChecklistItem.TDSStatus.PENDING if tds_inr > 0 else ChecklistItem.TDSStatus.NOT_APPLICABLE,
        **defaults,
    )


def sync_checklist_for_invoice_payment(payment) -> ChecklistItem | None:
    return sync_checklist_for_invoice(payment.invoice)


def sync_checklist_for_vendor_payment(vp: VendorPayment) -> ChecklistItem | None:
    if vp.status == VendorPayment.Status.CANCELLED:
        ChecklistItem.objects.filter(vendor_payment=vp).delete()
        return None

    fx = vp.exchange_rate_to_inr or Decimal("1.000000")
    taxable_inr = _q2(vp.taxable_amount * fx)
    gst_inr = _q2(vp.gst_itc_total * fx)
    tds_inr = _q2(vp.tds_amount * fx)
    gross_inr = _q2(vp.total_bill_amount * fx)
    ref_date = vp.payment_date or vp.bill_date

    defaults = {
        "direction": ChecklistItem.Direction.PAYABLE,
        "party_name": str(vp.vendor),
        "party_gstin": vp.vendor.gstin or "",
        "document_number": vp.bill_number,
        "transaction_date": ref_date,
        "financial_year": get_indian_fy(ref_date),
        "period_month": ref_date.month,
        "period_year": ref_date.year,
        "taxable_amount_inr": taxable_inr,
        "gst_amount_inr": gst_inr,
        "tds_amount_inr": tds_inr,
        "gross_amount_inr": gross_inr,
        "payment_status": vp.get_status_display(),
    }

    item = ChecklistItem.objects.filter(vendor_payment=vp).first()
    if item:
        for k, v in defaults.items():
            setattr(item, k, v)
        if gst_inr > 0 and item.gst_status == ChecklistItem.GSTStatus.NOT_APPLICABLE:
            item.gst_status = ChecklistItem.GSTStatus.PENDING
        if tds_inr > 0 and item.tds_status == ChecklistItem.TDSStatus.NOT_APPLICABLE:
            item.tds_status = ChecklistItem.TDSStatus.PENDING
        item.save()
        return item

    return ChecklistItem.objects.create(
        vendor_payment=vp,
        gst_status=ChecklistItem.GSTStatus.PENDING if gst_inr > 0 else ChecklistItem.GSTStatus.NOT_APPLICABLE,
        tds_status=ChecklistItem.TDSStatus.PENDING if tds_inr > 0 else ChecklistItem.TDSStatus.NOT_APPLICABLE,
        **defaults,
    )


def sync_all_checklist_items() -> dict:
    inv_count = 0
    for inv in Invoice.objects.select_related("client").exclude(status=Invoice.Status.CANCELLED):
        if sync_checklist_for_invoice(inv):
            inv_count += 1
    vp_count = 0
    for vp in VendorPayment.objects.select_related("vendor").exclude(status=VendorPayment.Status.CANCELLED):
        if sync_checklist_for_vendor_payment(vp):
            vp_count += 1
    return {"invoices_synced": inv_count, "vendor_payments_synced": vp_count}
