from decimal import ROUND_HALF_UP, Decimal

from apps.billing.models import TaxType
from apps.clients.models import Client

TWO_DP = Decimal("0.01")


def q2(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def determine_tax_type(company_state_code: str, client: Client) -> str:
    if client.gst_treatment == Client.GSTTreatment.EXPORT_LUT:
        return TaxType.EXPORT_ZERO
    if client.gst_treatment in (Client.GSTTreatment.EXPORT_IGST, Client.GSTTreatment.SEZ):
        return TaxType.IGST
    if (client.country or "").strip().lower() != "india":
        return TaxType.EXPORT_ZERO if client.currency.code.upper() != "INR" else TaxType.IGST
    if company_state_code and client.state_code and client.state_code == company_state_code:
        return TaxType.CGST_SGST
    return TaxType.IGST


def compute_line_tax(quantity, unit_price, gst_rate, tax_type: str) -> dict:
    qty = Decimal(str(quantity or 0))
    price = Decimal(str(unit_price or 0))
    rate = Decimal(str(gst_rate or 0))
    taxable = q2(qty * price)

    if tax_type == TaxType.EXPORT_ZERO:
        cgst_rate = sgst_rate = igst_rate = Decimal("0.00")
        cgst_amt = sgst_amt = igst_amt = Decimal("0.00")
    elif tax_type == TaxType.CGST_SGST:
        half = q2(rate / Decimal("2"))
        cgst_rate = sgst_rate = half
        igst_rate = Decimal("0.00")
        cgst_amt = q2(taxable * half / Decimal("100"))
        sgst_amt = q2(taxable * half / Decimal("100"))
        igst_amt = Decimal("0.00")
    else:  # IGST
        cgst_rate = sgst_rate = Decimal("0.00")
        igst_rate = q2(rate)
        cgst_amt = sgst_amt = Decimal("0.00")
        igst_amt = q2(taxable * igst_rate / Decimal("100"))

    return {
        "taxable_amount": taxable,
        "cgst_rate": cgst_rate,
        "sgst_rate": sgst_rate,
        "igst_rate": igst_rate,
        "cgst_amount": cgst_amt,
        "sgst_amount": sgst_amt,
        "igst_amount": igst_amt,
        "line_total": q2(taxable + cgst_amt + sgst_amt + igst_amt),
    }


def apply_document_totals(doc, items, save_items: bool = True):
    """Recalculates per-line GST amounts and updates document totals (including TDS for Invoice)."""
    tax_type = doc.tax_type
    subtotal = Decimal("0.00")
    cgst_total = Decimal("0.00")
    sgst_total = Decimal("0.00")
    igst_total = Decimal("0.00")

    for item in items:
        calc = compute_line_tax(item.quantity, item.unit_price, item.gst_rate, tax_type)
        for k, v in calc.items():
            setattr(item, k, v)
        if save_items and item.pk:
            item.save(
                update_fields=[
                    "taxable_amount",
                    "cgst_rate",
                    "sgst_rate",
                    "igst_rate",
                    "cgst_amount",
                    "sgst_amount",
                    "igst_amount",
                    "line_total",
                ]
            )
        subtotal += calc["taxable_amount"]
        cgst_total += calc["cgst_amount"]
        sgst_total += calc["sgst_amount"]
        igst_total += calc["igst_amount"]

    discount = q2(doc.discount_amount)
    if discount > subtotal:
        discount = subtotal
    taxable_total = q2(subtotal - discount)

    # Scale taxes proportionally if a document-level discount is applied
    if discount > 0 and subtotal > 0:
        ratio = taxable_total / subtotal
        cgst_total = q2(cgst_total * ratio)
        sgst_total = q2(sgst_total * ratio)
        igst_total = q2(igst_total * ratio)

    tax_total = q2(cgst_total + sgst_total + igst_total)
    grand_total = q2(taxable_total + tax_total)
    fx = Decimal(str(doc.exchange_rate_to_inr or 1))
    grand_total_inr = q2(grand_total * fx)

    doc.subtotal = q2(subtotal)
    doc.discount_amount = discount
    doc.taxable_total = taxable_total
    doc.cgst_total = q2(cgst_total)
    doc.sgst_total = q2(sgst_total)
    doc.igst_total = q2(igst_total)
    doc.tax_total = tax_total
    doc.grand_total = grand_total
    doc.grand_total_inr = grand_total_inr

    # Invoice-specific TDS receivable calculation (TDS is calculated on taxable value excluding GST)
    if hasattr(doc, "tds_rate"):
        tds_rate = Decimal(str(doc.tds_rate or 0))
        doc.tds_amount = q2(taxable_total * tds_rate / Decimal("100"))
        doc.net_receivable = q2(grand_total - doc.tds_amount)
        if doc.pk:
            doc.recalculate_settlement(save=False)
        else:
            doc.balance_due = grand_total
