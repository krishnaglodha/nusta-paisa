import csv
import json
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.billing.models import Invoice, InvoiceItem, InvoicePayment, TaxType
from apps.billing.services.tax import apply_document_totals
from apps.checklist.services import sync_checklist_for_invoice
from apps.clients.models import Client
from apps.core.constants import INDIAN_STATE_MAP
from apps.core.models import Currency

TWO_DP = Decimal("0.01")

CLIENT_ALIASES = {
    "satsense solutions ltd.": "satsense solutions limited",
}

CURRENCY_META = {
    "ZAR": ("South African Rand", "R", Decimal("4.900000")),
}


def _clean(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", val.replace("\xa0", " ").replace("\t", " ")).strip()


def _parse_date(val: str | None) -> date | None:
    s = _clean(val)
    if not s:
        return None
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _dec(val: str | None, default: str = "0") -> Decimal:
    s = _clean(val).replace(",", "")
    if not s or s == "-":
        return Decimal(default)
    try:
        return Decimal(s)
    except Exception:
        return Decimal(default)


def _map_payment_mode(raw: str) -> str:
    s = _clean(raw).upper()
    if "UPI" in s:
        return InvoicePayment.PaymentMode.UPI
    if "CHEQUE" in s or "CHECK" in s:
        return InvoicePayment.PaymentMode.CHEQUE
    if "RTGS" in s:
        return InvoicePayment.PaymentMode.RTGS
    if "IMPS" in s:
        return InvoicePayment.PaymentMode.IMPS
    if "WIRE" in s or "SWIFT" in s or "TRANSFERWISE" in s or "WISE" in s or "PAYPAL" in s:
        return InvoicePayment.PaymentMode.WIRE_SWIFT
    if "NEFT" in s or "ACCOUNT" in s or "BANK" in s or "PROFORMA" in s:
        return InvoicePayment.PaymentMode.NEFT
    return InvoicePayment.PaymentMode.OTHER


IGNORED_DEFAULT_TERMS = {
    "please pay within 7 days from the date of invoice",
    "please quote invoice number when remitting funds.",
    "please quote invoice number when remitting funds",
}


def _parse_terms(raw: str | None) -> str:
    s = _clean(raw)
    if not s:
        return ""
    lines = []
    if s.startswith("["):
        try:
            arr = json.loads(s)
            if isinstance(arr, list):
                lines = [str(x).strip() for x in arr if str(x).strip()]
        except Exception:
            lines = [s]
    else:
        lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    filtered = [ln for ln in lines if ln.lower() not in IGNORED_DEFAULT_TERMS]
    return "\n".join(filtered)


class Command(BaseCommand):
    help = "Import multi-line Refrens invoices from invoices.csv idempotently."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default="invoices.csv")
        parser.add_argument("--owner", default="ceo")

    @transaction.atomic
    def handle(self, *args, **options):
        path = Path(options["csv_path"])
        if not path.exists():
            raise CommandError(f"CSV file not found: {path}")

        owner = (
            User.objects.filter(username=options["owner"]).first() or User.objects.filter(is_superuser=True).first()
        )
        if not owner:
            raise CommandError("No owner user found.")

        # Ensure currencies exist (including ZAR)
        currencies = {c.code.upper(): c for c in Currency.objects.all()}
        for code, (name, sym, fallback) in CURRENCY_META.items():
            if code not in currencies:
                currencies[code] = Currency.objects.create(
                    code=code, name=name, symbol=sym, fallback_rate_to_inr=fallback, is_active=True
                )
                self.stdout.write(self.style.WARNING(f"Created currency: {code}"))

        # Normalized client lookup
        client_map = {_clean(c.name).lower(): c for c in Client.objects.all()}

        # Group by composite signature so colliding Refrens numbers (e.g., #431 BOS vs INVOICE, #337) never merge
        by_number: dict[str, list[tuple[tuple, list[dict]]]] = defaultdict(list)
        temp_grouped: dict[tuple, list[dict]] = defaultdict(list)
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                series = _clean(row.get("invoiceNumberSeries"))
                num = _clean(row.get("invoiceNumber")) or _clean(row.get("voucherNumber"))
                if not num:
                    continue
                base_key = f"{series}{num}" if series else num
                sig = (
                    base_key,
                    _clean(row.get("clientName")).lower(),
                    _clean(row.get("currency")).upper(),
                    _clean(row.get("voucherType")).upper(),
                    _clean(row.get("voucherDate")),
                )
                temp_grouped[sig].append(row)

        for sig, rows in temp_grouped.items():
            by_number[sig[0]].append((sig, rows))

        grouped: dict[str, list[dict]] = {}
        for base_key, entries in by_number.items():
            if len(entries) == 1:
                grouped[base_key] = entries[0][1]
            else:
                for i, (sig, rows) in enumerate(sorted(entries, key=lambda x: (x[0][2], x[0][3], x[0][4]))):
                    if i == 0:
                        grouped[base_key] = rows
                    else:
                        suffix = sig[2] if sig[2] and sig[2] != entries[0][0][2] else str(i + 1)
                        inv_key = f"{base_key}-{suffix}"
                        grouped[inv_key] = rows
                        self.stdout.write(
                            self.style.WARNING(
                                f"Split colliding invoice #{base_key} -> '{inv_key}' ({sig[1]}, {sig[2]}, {sig[3]})"
                            )
                        )

        today = date.today()
        created = 0
        updated = 0
        auto_clients = 0
        payments_created = 0
        checklist_synced = 0

        for inv_number, rows in grouped.items():
            head = rows[0]
            raw_client = _clean(head.get("clientName"))
            norm_client = raw_client.lower()
            lookup = CLIENT_ALIASES.get(norm_client, norm_client)
            client = client_map.get(lookup)

            cur_code = _clean(head.get("currency")).upper() or "INR"
            currency = currencies.get(cur_code) or currencies["INR"]

            if not client:
                client = Client.objects.create(
                    name=raw_client or f"Unknown ({inv_number})",
                    company_name=raw_client or f"Unknown ({inv_number})",
                    email=_clean(head.get("clientEmail")),
                    currency=currency,
                    country=(
                        "India"
                        if _clean(head.get("clientCountry")).upper() in ("", "IN")
                        else _clean(head.get("clientCountry"))
                    ),
                    gst_treatment=(
                        Client.GSTTreatment.REGISTERED_REGULAR
                        if _clean(head.get("clientGstin"))
                        else Client.GSTTreatment.UNREGISTERED
                    ),
                    gstin=_clean(head.get("clientGstin")).upper()[:15],
                    created_by=owner,
                    notes="Auto-created during invoices.csv import",
                )
                client_map[lookup] = client
                auto_clients += 1

            issue_date = _parse_date(head.get("voucherDate")) or today
            due_date = _parse_date(head.get("dueDate")) or issue_date
            raw_status = _clean(head.get("status")).upper()

            # Determine tax type from CSV tax columns
            total_cgst = sum((_dec(r.get("cgst")) for r in rows), Decimal("0"))
            total_sgst = sum((_dec(r.get("sgst")) for r in rows), Decimal("0"))
            total_igst = sum((_dec(r.get("igst")) for r in rows), Decimal("0"))
            voucher_type = _clean(head.get("voucherType")).upper()
            igst_flag = _clean(head.get("igstTax")).lower() == "yes"

            if total_igst > 0 or (igst_flag and (total_cgst + total_sgst) == 0 and cur_code == "INR"):
                tax_type = TaxType.IGST
            elif total_cgst > 0 or total_sgst > 0:
                tax_type = TaxType.CGST_SGST
            elif voucher_type == "BOS" or cur_code != "INR":
                tax_type = TaxType.EXPORT_ZERO
            else:
                tax_type = TaxType.IGST if igst_flag else TaxType.CGST_SGST

            pos_raw = _clean(head.get("placeOfSupply"))
            if pos_raw in INDIAN_STATE_MAP:
                pos_label = f"{pos_raw} - {INDIAN_STATE_MAP[pos_raw]}"
            elif pos_raw == "99" or cur_code != "INR":
                pos_label = "Export (LUT)"
            else:
                pos_label = client.place_of_supply_label

            paid_amt = _dec(head.get("paidAmount"))
            tds_amt = _dec(head.get("tds"))
            discount = _dec(head.get("discountOnTotal"))
            fx_rate = currency.latest_rate_to_inr if cur_code != "INR" else Decimal("1.000000")

            # Initial status before payment settlement
            if raw_status == "DRAFT":
                init_status = Invoice.Status.DRAFT
            elif raw_status == "PAID":
                init_status = Invoice.Status.PAID
            elif raw_status == "PARTIAL":
                init_status = Invoice.Status.PARTIALLY_PAID
            else:
                init_status = Invoice.Status.OVERDUE if due_date < today else Invoice.Status.SENT

            notes_chunks = []
            if _clean(head.get("notes")):
                notes_chunks.append(_clean(head.get("notes")))
            if _clean(head.get("poNumber")):
                notes_chunks.append(f"PO: {_clean(head.get('poNumber'))}")
            notes_text = "\n".join(notes_chunks)

            inv = Invoice.objects.filter(number=inv_number).first()
            is_new = inv is None
            if is_new:
                inv = Invoice(number=inv_number, created_by=owner)

            inv.client = client
            inv.currency = currency
            inv.exchange_rate_to_inr = fx_rate
            inv.issue_date = issue_date
            inv.due_date = due_date
            inv.tax_type = tax_type
            inv.place_of_supply = pos_label
            inv.discount_amount = discount
            inv.notes = notes_text
            inv.terms = _parse_terms(head.get("terms"))
            inv.bank_account = client.default_bank_account
            inv.status = init_status
            inv.save()

            # Rebuild line items cleanly
            inv.items.all().delete()
            taxable_sum = Decimal("0")
            for idx, r in enumerate(rows):
                item_name = _clean(r.get("lineItem"))
                desc_extra = (r.get("description") or "").replace("\r\n", "\n").strip()
                if item_name and desc_extra and desc_extra != item_name:
                    combined_desc = f"**{item_name}**\n{desc_extra}"
                else:
                    combined_desc = item_name or desc_extra or "Service"
                qty = _dec(r.get("quantity"), "1")
                if qty <= 0:
                    qty = Decimal("1")
                rate = _dec(r.get("rate"), "0")
                if rate == 0 and _dec(r.get("amount")) > 0:
                    rate = (_dec(r.get("amount")) / qty).quantize(TWO_DP, rounding=ROUND_HALF_UP)
                gst_rate = _dec(r.get("taxRate"), "0")
                if tax_type == TaxType.EXPORT_ZERO:
                    gst_rate = Decimal("0")
                InvoiceItem.objects.create(
                    invoice=inv,
                    description=combined_desc,
                    hsn_sac=_clean(r.get("hsn"))[:20] or "998314",
                    quantity=qty,
                    unit=_clean(r.get("unit"))[:30] or "Nos",
                    unit_price=rate,
                    gst_rate=gst_rate,
                    sort_order=idx,
                )
                taxable_sum += qty * rate

            if tds_amt > 0 and taxable_sum > 0:
                inv.tds_rate = (tds_amt / taxable_sum * Decimal("100")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            else:
                inv.tds_rate = Decimal("0.00")

            apply_document_totals(inv, inv.items.all())
            inv.save()

            # Replace imported payment snapshot idempotently
            inv.payments.filter(notes="Imported from invoices.csv").delete()
            if paid_amt > 0 or tds_amt > 0:
                pmt_date = _parse_date(head.get("paymentDate")) or issue_date
                InvoicePayment.objects.create(
                    invoice=inv,
                    payment_date=pmt_date,
                    amount_received=paid_amt,
                    tds_deducted=tds_amt,
                    payment_mode=_map_payment_mode(head.get("paymentMethod", "")),
                    reference_number=f"Refrens #{inv_number}",
                    notes="Imported from invoices.csv",
                    recorded_by=owner,
                )
                payments_created += 1

            inv.refresh_from_db()
            # Respect CSV explicit PAID/DRAFT status if minor rounding drift exists
            if raw_status == "PAID" and inv.status != Invoice.Status.PAID:
                inv.status = Invoice.Status.PAID
                inv.balance_due = Decimal("0.00")
                inv.save(update_fields=["status", "balance_due", "updated_at"])
            elif raw_status == "DRAFT":
                inv.status = Invoice.Status.DRAFT
                inv.save(update_fields=["status", "updated_at"])

            if sync_checklist_for_invoice(inv):
                checklist_synced += 1

            if is_new:
                created += 1
            else:
                updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Invoices import finished: created={created}, updated={updated}, "
                f"payments_created={payments_created}, checklist_synced={checklist_synced}, "
                f"auto_clients={auto_clients}"
            )
        )
