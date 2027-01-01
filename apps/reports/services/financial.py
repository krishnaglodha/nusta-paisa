import calendar
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from apps.billing.models import Invoice, InvoicePayment
from apps.core.services.numbering import get_quarter_bounds
from apps.vendors.models import VendorPayment

TWO_DP = Decimal("0.01")


def _q2(val) -> Decimal:
    return Decimal(str(val or 0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def build_period_financial_report(label: str, start_date: date, end_date: date) -> dict:
    invoices = (
        Invoice.objects.select_related("client", "currency")
        .exclude(status__in=[Invoice.Status.DRAFT, Invoice.Status.CANCELLED])
        .filter(issue_date__gte=start_date, issue_date__lte=end_date)
    )
    payments = InvoicePayment.objects.select_related("invoice", "invoice__currency").filter(
        payment_date__gte=start_date, payment_date__lte=end_date
    )
    vps = (
        VendorPayment.objects.select_related("vendor", "currency")
        .exclude(status=VendorPayment.Status.CANCELLED)
        .filter(bill_date__gte=start_date, bill_date__lte=end_date)
    )

    invoiced_inr = sum((inv.grand_total_inr for inv in invoices), Decimal("0.00"))
    output_gst_inr = sum((_q2(inv.tax_total * (inv.exchange_rate_to_inr or 1)) for inv in invoices), Decimal("0.00"))
    expected_tds_inr = sum(
        (_q2(inv.tds_amount * (inv.exchange_rate_to_inr or 1)) for inv in invoices), Decimal("0.00")
    )
    pending_receivables_inr = sum(
        (_q2(inv.balance_due * (inv.exchange_rate_to_inr or 1)) for inv in invoices), Decimal("0.00")
    )

    collected_inr = sum((p.amount_received_inr for p in payments), Decimal("0.00"))
    tds_deducted_by_clients_inr = sum(
        (_q2(p.tds_deducted * (p.invoice.exchange_rate_to_inr or 1)) for p in payments), Decimal("0.00")
    )

    vendor_spend_inr = sum((v.total_bill_inr for v in vps), Decimal("0.00"))
    vendor_paid_inr = sum((_q2(v.amount_paid * (v.exchange_rate_to_inr or 1)) for v in vps), Decimal("0.00"))
    vendor_tds_payable_inr = sum((_q2(v.tds_amount * (v.exchange_rate_to_inr or 1)) for v in vps), Decimal("0.00"))
    vendor_itc_inr = sum((_q2(v.gst_itc_total * (v.exchange_rate_to_inr or 1)) for v in vps), Decimal("0.00"))

    by_currency = defaultdict(lambda: {"code": "", "amount_fx": Decimal("0"), "amount_inr": Decimal("0"), "count": 0})
    for inv in invoices:
        b = by_currency[inv.currency.code]
        b["code"] = inv.currency.code
        b["amount_fx"] += inv.grand_total
        b["amount_inr"] += inv.grand_total_inr
        b["count"] += 1

    return {
        "report": label,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "summary": {
            "invoice_count": invoices.count(),
            "invoiced_inr": str(_q2(invoiced_inr)),
            "output_gst_inr": str(_q2(output_gst_inr)),
            "collected_inr": str(_q2(collected_inr)),
            "pending_receivables_inr": str(_q2(pending_receivables_inr)),
            "expected_tds_receivable_inr": str(_q2(expected_tds_inr)),
            "tds_deducted_by_clients_inr": str(_q2(tds_deducted_by_clients_inr)),
            "vendor_bills_count": vps.count(),
            "vendor_spend_inr": str(_q2(vendor_spend_inr)),
            "vendor_paid_inr": str(_q2(vendor_paid_inr)),
            "vendor_itc_inr": str(_q2(vendor_itc_inr)),
            "vendor_tds_payable_inr": str(_q2(vendor_tds_payable_inr)),
            "net_accrual_profit_inr": str(_q2(invoiced_inr - vendor_spend_inr)),
            "net_cashflow_inr": str(_q2(collected_inr - vendor_paid_inr)),
        },
        "currency_breakdown": [
            {
                "code": b["code"],
                "count": b["count"],
                "amount_fx": str(_q2(b["amount_fx"])),
                "amount_inr": str(_q2(b["amount_inr"])),
            }
            for b in by_currency.values()
        ],
        "invoices": [
            {
                "number": inv.number,
                "date": str(inv.issue_date),
                "client": str(inv.client),
                "currency": inv.currency.code,
                "grand_total_fx": str(inv.grand_total),
                "grand_total_inr": str(inv.grand_total_inr),
                "status": inv.get_status_display(),
            }
            for inv in invoices
        ],
        "vendor_payments": [
            {
                "bill_number": v.bill_number,
                "bill_date": str(v.bill_date),
                "vendor": str(v.vendor),
                "total_bill_inr": str(v.total_bill_inr),
                "tds_inr": str(_q2(v.tds_amount * (v.exchange_rate_to_inr or 1))),
                "status": v.get_status_display(),
            }
            for v in vps
        ],
    }


def build_monthly_report(year: int, month: int) -> dict:
    last_day = calendar.monthrange(year, month)[1]
    start_dt = date(year, month, 1)
    end_dt = date(year, month, last_day)
    return build_period_financial_report(f"Monthly Report — {start_dt:%B %Y}", start_dt, end_dt)


def build_quarterly_report(fy: str, quarter: int) -> dict:
    start_dt, end_dt = get_quarter_bounds(fy, quarter)
    return build_period_financial_report(f"Quarterly Report — FY {fy} Q{quarter}", start_dt, end_dt)
