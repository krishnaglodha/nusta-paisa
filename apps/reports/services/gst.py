from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from apps.billing.models import Invoice, TaxType
from apps.clients.models import Client
from apps.vendors.models import VendorPayment

TWO_DP = Decimal("0.01")


def _q2(val) -> Decimal:
    return Decimal(str(val or 0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def build_gstr1_report(start_date: date, end_date: date) -> dict:
    invoices = (
        Invoice.objects.select_related("client", "currency")
        .prefetch_related("items")
        .exclude(status__in=[Invoice.Status.DRAFT, Invoice.Status.CANCELLED])
        .filter(issue_date__gte=start_date, issue_date__lte=end_date)
        .order_by("issue_date", "number")
    )

    b2b, b2cl, exports = [], [], []
    b2cs_map = defaultdict(
        lambda: {
            "place_of_supply": "",
            "taxable_inr": Decimal("0"),
            "cgst_inr": Decimal("0"),
            "sgst_inr": Decimal("0"),
            "igst_inr": Decimal("0"),
        }
    )
    hsn_map = defaultdict(
        lambda: {
            "hsn_sac": "",
            "quantity": Decimal("0"),
            "taxable_inr": Decimal("0"),
            "cgst_inr": Decimal("0"),
            "sgst_inr": Decimal("0"),
            "igst_inr": Decimal("0"),
            "total_inr": Decimal("0"),
        }
    )

    totals = {
        "taxable_inr": Decimal("0"),
        "cgst_inr": Decimal("0"),
        "sgst_inr": Decimal("0"),
        "igst_inr": Decimal("0"),
        "grand_total_inr": Decimal("0"),
    }

    for inv in invoices:
        fx = inv.exchange_rate_to_inr or Decimal("1")
        taxable_inr = _q2(inv.taxable_total * fx)
        cgst_inr = _q2(inv.cgst_total * fx)
        sgst_inr = _q2(inv.sgst_total * fx)
        igst_inr = _q2(inv.igst_total * fx)
        total_inr = _q2(inv.grand_total * fx)

        totals["taxable_inr"] += taxable_inr
        totals["cgst_inr"] += cgst_inr
        totals["sgst_inr"] += sgst_inr
        totals["igst_inr"] += igst_inr
        totals["grand_total_inr"] += total_inr

        row = {
            "invoice_number": inv.number,
            "invoice_date": str(inv.issue_date),
            "client_name": str(inv.client),
            "gstin": inv.client.gstin,
            "place_of_supply": inv.place_of_supply,
            "currency": inv.currency.code,
            "invoice_value_fx": str(inv.grand_total),
            "taxable_inr": str(taxable_inr),
            "cgst_inr": str(cgst_inr),
            "sgst_inr": str(sgst_inr),
            "igst_inr": str(igst_inr),
            "total_inr": str(total_inr),
            "tax_type": inv.tax_type,
        }

        if inv.client.gst_treatment in (Client.GSTTreatment.EXPORT_LUT, Client.GSTTreatment.EXPORT_IGST):
            exports.append(row)
        elif inv.client.gst_treatment in (
            Client.GSTTreatment.REGISTERED_REGULAR,
            Client.GSTTreatment.REGISTERED_COMPOSITION,
            Client.GSTTreatment.SEZ,
        ):
            b2b.append(row)
        elif inv.tax_type == TaxType.IGST and total_inr > Decimal("250000.00"):
            b2cl.append(row)
        else:
            key = inv.place_of_supply or "Unknown"
            bucket = b2cs_map[key]
            bucket["place_of_supply"] = key
            bucket["taxable_inr"] += taxable_inr
            bucket["cgst_inr"] += cgst_inr
            bucket["sgst_inr"] += sgst_inr
            bucket["igst_inr"] += igst_inr

        for item in inv.items.all():
            hk = item.hsn_sac or "998314"
            hb = hsn_map[hk]
            hb["hsn_sac"] = hk
            hb["quantity"] += item.quantity
            hb["taxable_inr"] += _q2(item.taxable_amount * fx)
            hb["cgst_inr"] += _q2(item.cgst_amount * fx)
            hb["sgst_inr"] += _q2(item.sgst_amount * fx)
            hb["igst_inr"] += _q2(item.igst_amount * fx)
            hb["total_inr"] += _q2(item.line_total * fx)

    b2cs = [{k: str(v) if isinstance(v, Decimal) else v for k, v in b.items()} for b in b2cs_map.values()]
    hsn_summary = [{k: str(v) if isinstance(v, Decimal) else v for k, v in h.items()} for h in hsn_map.values()]

    return {
        "report": "GSTR-1",
        "start_date": str(start_date),
        "end_date": str(end_date),
        "b2b": b2b,
        "b2cl": b2cl,
        "b2cs": b2cs,
        "exports": exports,
        "hsn_summary": hsn_summary,
        "totals": {k: str(_q2(v)) for k, v in totals.items()},
    }


def build_gstr3b_report(start_date: date, end_date: date) -> dict:
    invoices = (
        Invoice.objects.select_related("client")
        .exclude(status__in=[Invoice.Status.DRAFT, Invoice.Status.CANCELLED])
        .filter(issue_date__gte=start_date, issue_date__lte=end_date)
    )
    vps = VendorPayment.objects.exclude(status=VendorPayment.Status.CANCELLED).filter(
        bill_date__gte=start_date, bill_date__lte=end_date
    )

    out_taxable = out_zero = out_cgst = out_sgst = out_igst = Decimal("0.00")
    for inv in invoices:
        fx = inv.exchange_rate_to_inr or Decimal("1")
        if inv.tax_type == TaxType.EXPORT_ZERO:
            out_zero += _q2(inv.taxable_total * fx)
        else:
            out_taxable += _q2(inv.taxable_total * fx)
            out_cgst += _q2(inv.cgst_total * fx)
            out_sgst += _q2(inv.sgst_total * fx)
            out_igst += _q2(inv.igst_total * fx)

    itc_cgst = itc_sgst = itc_igst = Decimal("0.00")
    for vp in vps:
        fx = vp.exchange_rate_to_inr or Decimal("1")
        itc_cgst += _q2(vp.cgst_amount * fx)
        itc_sgst += _q2(vp.sgst_amount * fx)
        itc_igst += _q2(vp.igst_amount * fx)

    net_cgst = out_cgst - itc_cgst
    net_sgst = out_sgst - itc_sgst
    net_igst = out_igst - itc_igst
    out_total = out_cgst + out_sgst + out_igst
    itc_total = itc_cgst + itc_sgst + itc_igst

    return {
        "report": "GSTR-3B",
        "start_date": str(start_date),
        "end_date": str(end_date),
        "outward_supplies": {
            "taxable_value_inr": str(_q2(out_taxable)),
            "zero_rated_exports_inr": str(_q2(out_zero)),
            "cgst_inr": str(_q2(out_cgst)),
            "sgst_inr": str(_q2(out_sgst)),
            "igst_inr": str(_q2(out_igst)),
            "total_tax_inr": str(_q2(out_total)),
        },
        "eligible_itc": {
            "cgst_inr": str(_q2(itc_cgst)),
            "sgst_inr": str(_q2(itc_sgst)),
            "igst_inr": str(_q2(itc_igst)),
            "total_itc_inr": str(_q2(itc_total)),
        },
        "net_tax_payable": {
            "cgst_inr": str(_q2(net_cgst)),
            "sgst_inr": str(_q2(net_sgst)),
            "igst_inr": str(_q2(net_igst)),
            "total_net_inr": str(_q2(out_total - itc_total)),
        },
    }
