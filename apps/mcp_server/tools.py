from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.permissions import has_permission, scope_queryset
from apps.billing.models import (
    Invoice,
    InvoiceItem,
    InvoicePayment,
    ProformaInvoice,
    Quotation,
    QuotationItem,
    RecurringInvoiceSchedule,
)
from apps.billing.services.conversion import (
    convert_proforma_to_invoice,
    convert_quotation_to_invoice,
    convert_quotation_to_proforma,
)
from apps.billing.services.recurring import generate_recurring_invoice
from apps.billing.services.tax import apply_document_totals, determine_tax_type
from apps.checklist.models import ChecklistItem
from apps.checklist.services import (
    sync_all_checklist_items,
    sync_checklist_for_invoice,
    sync_checklist_for_invoice_payment,
    sync_checklist_for_vendor_payment,
)
from apps.clients.models import Client
from apps.core.models import CompanyBankAccount, CompanySettings, Currency, DocumentSequence
from apps.core.services.exchange_rate import fetch_and_store_rates, get_latest_rate_to_inr
from apps.core.services.numbering import get_indian_fy, next_document_number
from apps.documents.models import FinanceDocument
from apps.notifications.models import EmailLog
from apps.notifications.tasks import send_document_email_task, send_payment_reminders_task
from apps.reports.services.financial import build_monthly_report, build_quarterly_report
from apps.reports.services.gst import build_gstr1_report, build_gstr3b_report
from apps.vendors.models import Vendor, VendorPayment

TOOLS: dict[str, dict] = {}


def register_tool(name: str, description: str, input_schema: dict, permission: str):
    def decorator(fn):
        TOOLS[name] = {
            "name": name,
            "description": description,
            "inputSchema": input_schema,
            "permission": permission,
            "handler": fn,
        }
        return fn

    return decorator


def list_tools_for_user(user) -> list[dict]:
    result = []
    for tool in TOOLS.values():
        if has_permission(user, tool["permission"]):
            result.append(
                {
                    "name": tool["name"],
                    "description": tool["description"],
                    "inputSchema": tool["inputSchema"],
                }
            )
    return result


def call_tool_for_user(user, name: str, arguments: dict | None):
    tool = TOOLS.get(name)
    if not tool:
        raise KeyError(f"Unknown tool: {name}")
    if not has_permission(user, tool["permission"]):
        raise PermissionError(f"Forbidden: role '{user.role}' cannot invoke '{name}'.")
    return tool["handler"](user, arguments or {})


# ---- Helpers ----
def _d(val, default=None):
    return date.fromisoformat(val) if val else default


def _dec(val, default="0"):
    return Decimal(str(default if val is None else val))


def _serialize_client(c: Client) -> dict:
    return {
        "id": c.pk,
        "name": c.name,
        "company_name": c.company_name,
        "email": c.email,
        "currency": c.currency.code,
        "default_bank_account_id": c.default_bank_account_id,
        "default_bank_account": str(c.default_bank_account) if c.default_bank_account else None,
        "gst_treatment": c.gst_treatment,
        "state_code": c.state_code,
        "country": c.country,
        "gstin": c.gstin,
        "default_tds_rate": str(c.default_tds_rate),
        "is_active": c.is_active,
        "created_by": c.created_by.username,
    }


def _serialize_doc(doc, include_items=False) -> dict:
    data = {
        "id": str(doc.pk),
        "number": doc.number,
        "client_id": doc.client_id,
        "client": str(doc.client),
        "currency": doc.currency.code,
        "exchange_rate_to_inr": str(doc.exchange_rate_to_inr),
        "issue_date": str(doc.issue_date),
        "tax_type": doc.tax_type,
        "place_of_supply": doc.place_of_supply,
        "taxable_total": str(doc.taxable_total),
        "cgst_total": str(doc.cgst_total),
        "sgst_total": str(doc.sgst_total),
        "igst_total": str(doc.igst_total),
        "grand_total": str(doc.grand_total),
        "grand_total_inr": str(doc.grand_total_inr),
        "status": doc.status,
    }
    if hasattr(doc, "due_date"):
        data["due_date"] = str(doc.due_date)
    if hasattr(doc, "valid_until"):
        data["valid_until"] = str(doc.valid_until)
    if isinstance(doc, Invoice):
        data.update(
            {
                "tds_rate": str(doc.tds_rate),
                "tds_amount": str(doc.tds_amount),
                "amount_paid": str(doc.amount_paid),
                "tds_deducted": str(doc.tds_deducted),
                "balance_due": str(doc.balance_due),
                "is_recurring_template": doc.is_recurring_template,
            }
        )
    if include_items:
        data["items"] = [
            {
                "description": i.description,
                "hsn_sac": i.hsn_sac,
                "quantity": str(i.quantity),
                "unit": i.unit,
                "unit_price": str(i.unit_price),
                "gst_rate": str(i.gst_rate),
                "line_total": str(i.line_total),
            }
            for i in doc.items.all()
        ]
    return data


def _create_line_items(model, fk_name, doc, items_payload):
    for idx, it in enumerate(items_payload or []):
        model.objects.create(
            **{fk_name: doc},
            description=it["description"],
            hsn_sac=it.get("hsn_sac", "998314"),
            quantity=_dec(it.get("quantity"), "1"),
            unit=it.get("unit", "Nos"),
            unit_price=_dec(it.get("unit_price"), "0"),
            gst_rate=_dec(it.get("gst_rate"), "18"),
            sort_order=idx,
        )


# ===================== COMPANY & CURRENCIES =====================
@register_tool(
    "get_company_settings",
    "Read company profile, GSTIN, state code, brand colors, bank details, and reminder settings.",
    {"type": "object", "properties": {}},
    "settings.view",
)
def _get_company(user, args):
    c = CompanySettings.load()
    return {
        "company_name": c.company_name,
        "legal_name": c.legal_name,
        "email": c.email,
        "city": c.city,
        "state_code": c.state_code,
        "gstin": c.gstin,
        "pan": c.pan,
        "lut_number": c.lut_number,
        "primary_color": c.primary_color,
        "secondary_color": c.secondary_color,
        "bank_name": c.bank_name,
        "account_number": c.account_number,
        "ifsc_code": c.ifsc_code,
        "swift_code": c.swift_code,
        "brevo_enabled": c.brevo_enabled,
        "brevo_sender_email": c.brevo_sender_email,
        "brevo_sender_name": c.brevo_sender_name,
        "reminders_enabled": c.reminders_enabled,
    }


@register_tool(
    "list_bank_accounts",
    "List company bank accounts (CEO only).",
    {"type": "object", "properties": {}},
    "settings.view",
)
def _list_bank_accounts(user, args):
    return [
        {
            "id": a.pk,
            "label": a.label,
            "bank_name": a.bank_name,
            "account_holder_name": a.account_holder_name,
            "account_number": a.account_number,
            "ifsc_code": a.ifsc_code,
            "swift_code": a.swift_code,
            "iban": a.iban,
            "upi_id": a.upi_id,
            "currency": a.currency.code if a.currency else None,
            "is_default": a.is_default,
            "is_active": a.is_active,
        }
        for a in CompanyBankAccount.objects.select_related("currency").all()
    ]


@register_tool(
    "create_bank_account",
    "Add a new company bank account (CEO only).",
    {
        "type": "object",
        "required": ["label", "bank_name", "account_holder_name", "account_number"],
        "properties": {
            "label": {"type": "string"},
            "bank_name": {"type": "string"},
            "account_holder_name": {"type": "string"},
            "account_number": {"type": "string"},
            "ifsc_code": {"type": "string"},
            "branch": {"type": "string"},
            "swift_code": {"type": "string"},
            "iban": {"type": "string"},
            "upi_id": {"type": "string"},
            "currency_code": {"type": "string"},
            "is_default": {"type": "boolean"},
        },
    },
    "settings.write",
)
def _create_bank_account(user, args):
    cur = Currency.objects.filter(code=args["currency_code"].upper()).first() if args.get("currency_code") else None
    acc = CompanyBankAccount.objects.create(
        company=CompanySettings.load(),
        label=args["label"],
        bank_name=args["bank_name"],
        account_holder_name=args["account_holder_name"],
        account_number=args["account_number"],
        ifsc_code=args.get("ifsc_code", ""),
        branch=args.get("branch", ""),
        swift_code=args.get("swift_code", ""),
        iban=args.get("iban", ""),
        upi_id=args.get("upi_id", ""),
        currency=cur,
        is_default=bool(args.get("is_default", False)),
    )
    return {"id": acc.pk, "label": acc.label, "is_default": acc.is_default}


@register_tool(
    "delete_bank_account",
    "Delete a company bank account (CEO only).",
    {"type": "object", "required": ["bank_account_id"], "properties": {"bank_account_id": {"type": "integer"}}},
    "settings.write",
)
def _delete_bank_account(user, args):
    CompanyBankAccount.objects.get(pk=args["bank_account_id"]).delete()
    return {"deleted": True}


@register_tool(
    "list_currencies",
    "List active currencies and their latest INR exchange rates.",
    {"type": "object", "properties": {}},
    "currencies.view",
)
def _list_currencies(user, args):
    return [
        {"code": c.code, "name": c.name, "symbol": c.symbol, "rate_to_inr": str(c.latest_rate_to_inr)}
        for c in Currency.objects.filter(is_active=True)
    ]


@register_tool(
    "refresh_exchange_rates",
    "Fetch latest FX rates from ExchangeRate-API v6 (/latest/USD) and store INR conversions.",
    {"type": "object", "properties": {}},
    "currencies.refresh",
)
def _refresh_rates(user, args):
    return fetch_and_store_rates()


# ===================== CLIENTS =====================
@register_tool(
    "list_clients",
    "List clients (Sales users only see their own created clients). Archived clients are excluded unless include_archived is true.",
    {
        "type": "object",
        "properties": {
            "search": {"type": "string"},
            "include_archived": {"type": "boolean"},
        },
    },
    "clients.view",
)
def _list_clients(user, args):
    qs = scope_queryset(user, Client.objects.select_related("currency", "created_by"))
    if not args.get("include_archived"):
        qs = qs.filter(is_active=True)
    q = (args.get("search") or "").strip()
    if q:
        qs = qs.filter(name__icontains=q) | qs.filter(company_name__icontains=q)
    return [_serialize_client(c) for c in qs[:100]]


@register_tool(
    "create_client",
    "Create a new client with currency and Indian GST treatment.",
    {
        "type": "object",
        "required": ["name", "email", "currency_code"],
        "properties": {
            "name": {"type": "string"},
            "company_name": {"type": "string"},
            "email": {"type": "string"},
            "currency_code": {"type": "string"},
            "default_bank_account_id": {"type": "integer"},
            "gst_treatment": {"type": "string"},
            "state_code": {"type": "string"},
            "country": {"type": "string"},
            "gstin": {"type": "string"},
            "default_tds_rate": {"type": "number"},
        },
    },
    "clients.write",
)
def _create_client(user, args):
    currency = Currency.objects.get(code=args["currency_code"].upper())
    client = Client.objects.create(
        name=args["name"],
        company_name=args.get("company_name", ""),
        email=args["email"],
        currency=currency,
        default_bank_account_id=args.get("default_bank_account_id"),
        gst_treatment=args.get("gst_treatment", Client.GSTTreatment.REGISTERED_REGULAR),
        state_code=args.get("state_code", ""),
        country=args.get("country", "India"),
        gstin=args.get("gstin", ""),
        default_tds_rate=_dec(args.get("default_tds_rate"), "0"),
        created_by=user,
    )
    return _serialize_client(client)


@register_tool(
    "delete_client",
    "Delete (or deactivate if linked) a client.",
    {"type": "object", "required": ["client_id"], "properties": {"client_id": {"type": "integer"}}},
    "clients.delete",
)
def _delete_client(user, args):
    client = scope_queryset(user, Client.objects.all()).get(pk=args["client_id"])
    try:
        client.delete()
        return {"deleted": True}
    except Exception:
        client.is_active = False
        client.save(update_fields=["is_active"])
        return {"deleted": False, "deactivated": True}


# ===================== QUOTATIONS =====================
@register_tool(
    "list_quotations",
    "List quotations (Sales scoped to own). Converted quotations are hidden unless status='CONVERTED' or include_converted is true.",
    {
        "type": "object",
        "properties": {"status": {"type": "string"}, "include_converted": {"type": "boolean"}},
    },
    "quotations.view",
)
def _list_quotations(user, args):
    qs = scope_queryset(user, Quotation.objects.select_related("client", "currency"))
    if args.get("status"):
        qs = qs.filter(status=args["status"])
    elif not args.get("include_converted"):
        qs = qs.exclude(status=Quotation.Status.CONVERTED)
    return [_serialize_doc(q) for q in qs[:100]]


@register_tool(
    "create_quotation",
    "Create a quotation with line items and automatic GST calculation.",
    {
        "type": "object",
        "required": ["client_id", "items"],
        "properties": {
            "client_id": {"type": "integer"},
            "valid_days": {"type": "integer"},
            "notes": {"type": "string"},
            "items": {"type": "array", "items": {"type": "object"}},
        },
    },
    "quotations.write",
)
def _create_quotation(user, args):
    client = scope_queryset(user, Client.objects.select_related("currency")).get(pk=args["client_id"])
    company = CompanySettings.load()
    today = date.today()
    with transaction.atomic():
        doc = Quotation.objects.create(
            number=next_document_number(DocumentSequence.DocType.QUOTATION, today),
            client=client,
            currency=client.currency,
            exchange_rate_to_inr=get_latest_rate_to_inr(client.currency.code),
            issue_date=today,
            valid_until=today + timedelta(days=int(args.get("valid_days", 30))),
            tax_type=determine_tax_type(company.state_code, client),
            place_of_supply=client.place_of_supply_label,
            notes=args.get("notes", ""),
            terms=company.default_terms,
            bank_account_id=client.default_bank_account_id,
            created_by=user,
        )
        _create_line_items(QuotationItem, "quotation", doc, args["items"])
        apply_document_totals(doc, doc.items.all())
        doc.save()
    return _serialize_doc(doc, include_items=True)


@register_tool(
    "convert_quotation_to_proforma",
    "Convert a quotation into a proforma invoice.",
    {"type": "object", "required": ["quotation_id"], "properties": {"quotation_id": {"type": "integer"}}},
    "quotations.convert_proforma",
)
def _qt_to_pi(user, args):
    qt = scope_queryset(user, Quotation.objects.all()).get(pk=args["quotation_id"])
    return _serialize_doc(convert_quotation_to_proforma(qt, user), include_items=True)


@register_tool(
    "convert_quotation_to_invoice",
    "Convert a quotation directly into a tax invoice (CEO only).",
    {"type": "object", "required": ["quotation_id"], "properties": {"quotation_id": {"type": "integer"}}},
    "quotations.convert_invoice",
)
def _qt_to_inv(user, args):
    qt = Quotation.objects.get(pk=args["quotation_id"])
    return _serialize_doc(convert_quotation_to_invoice(qt, user), include_items=True)


# ===================== PROFORMA INVOICES =====================
@register_tool(
    "list_proforma_invoices",
    "List proforma invoices (Sales scoped to own). Converted proformas are hidden unless status='CONVERTED' or include_converted is true.",
    {
        "type": "object",
        "properties": {"status": {"type": "string"}, "include_converted": {"type": "boolean"}},
    },
    "proformas.view",
)
def _list_pis(user, args):
    qs = scope_queryset(user, ProformaInvoice.objects.select_related("client", "currency"))
    if args.get("status"):
        qs = qs.filter(status=args["status"])
    elif not args.get("include_converted"):
        qs = qs.exclude(status=ProformaInvoice.Status.CONVERTED)
    return [_serialize_doc(p) for p in qs[:100]]


@register_tool(
    "convert_proforma_to_invoice",
    "Convert a proforma invoice into a tax invoice (CEO only).",
    {"type": "object", "required": ["proforma_id"], "properties": {"proforma_id": {"type": "integer"}}},
    "proformas.convert_invoice",
)
def _pi_to_inv(user, args):
    pi = ProformaInvoice.objects.get(pk=args["proforma_id"])
    return _serialize_doc(convert_proforma_to_invoice(pi, user), include_items=True)


# ===================== INVOICES & RECURRING =====================
@register_tool(
    "list_invoices",
    "List tax invoices with status, totals, TDS, and balances.",
    {"type": "object", "properties": {"status": {"type": "string"}}},
    "invoices.view",
)
def _list_invoices(user, args):
    qs = Invoice.objects.select_related("client", "currency")
    if args.get("status"):
        qs = qs.filter(status=args["status"])
    return [_serialize_doc(inv) for inv in qs[:100]]


@register_tool(
    "get_invoice",
    "Get full invoice details including line items.",
    {"type": "object", "required": ["invoice_id"], "properties": {"invoice_id": {"type": "string"}}},
    "invoices.view",
)
def _get_invoice(user, args):
    inv = Invoice.objects.select_related("client", "currency").get(pk=args["invoice_id"])
    return _serialize_doc(inv, include_items=True)


@register_tool(
    "create_invoice",
    "Create a tax invoice (optionally recurring with frequency, next_run_date, and DRAFT/SEND_EMAIL delivery mode).",
    {
        "type": "object",
        "required": ["client_id", "items"],
        "properties": {
            "client_id": {"type": "integer"},
            "issue_date": {"type": "string"},
            "due_days": {"type": "integer"},
            "tds_rate": {"type": "number"},
            "notes": {"type": "string"},
            "items": {"type": "array", "items": {"type": "object"}},
            "recurring": {
                "type": "object",
                "properties": {
                    "frequency": {"type": "string"},
                    "interval_days": {"type": "integer"},
                    "next_run_date": {"type": "string"},
                    "end_date": {"type": "string"},
                    "max_occurrences": {"type": "integer"},
                    "delivery_mode": {"type": "string"},
                    "refresh_fx_rate": {"type": "boolean"},
                },
            },
        },
    },
    "invoices.write",
)
def _create_invoice(user, args):
    client = Client.objects.select_related("currency").get(pk=args["client_id"])
    company = CompanySettings.load()
    issue_dt = _d(args.get("issue_date"), date.today())
    due_days = int(args.get("due_days", client.payment_terms_days or company.default_payment_terms_days))
    with transaction.atomic():
        inv = Invoice.objects.create(
            number=next_document_number(DocumentSequence.DocType.INVOICE, issue_dt),
            client=client,
            currency=client.currency,
            exchange_rate_to_inr=get_latest_rate_to_inr(client.currency.code),
            issue_date=issue_dt,
            due_date=issue_dt + timedelta(days=due_days),
            tax_type=determine_tax_type(company.state_code, client),
            place_of_supply=client.place_of_supply_label,
            tds_rate=_dec(args.get("tds_rate"), str(client.default_tds_rate)),
            notes=args.get("notes", ""),
            terms=company.default_terms,
            bank_account_id=client.default_bank_account_id,
            created_by=user,
        )
        _create_line_items(InvoiceItem, "invoice", inv, args["items"])
        apply_document_totals(inv, inv.items.all())
        inv.save()
        sync_checklist_for_invoice(inv)

        rec = args.get("recurring")
        if rec:
            next_dt = _d(rec.get("next_run_date"), issue_dt + timedelta(days=due_days))
            RecurringInvoiceSchedule.objects.create(
                template_invoice=inv,
                frequency=rec.get("frequency", RecurringInvoiceSchedule.Frequency.MONTHLY),
                interval_days=rec.get("interval_days"),
                anchor_day=next_dt.day,
                next_run_date=next_dt,
                end_date=_d(rec.get("end_date")),
                max_occurrences=rec.get("max_occurrences"),
                delivery_mode=rec.get("delivery_mode", RecurringInvoiceSchedule.DeliveryMode.DRAFT),
                refresh_fx_rate=bool(rec.get("refresh_fx_rate", True)),
                payment_terms_days=due_days,
                created_by=user,
            )
    return _serialize_doc(inv, include_items=True)


@register_tool(
    "record_invoice_payment",
    "Record cash payment and TDS deducted for an invoice.",
    {
        "type": "object",
        "required": ["invoice_id", "amount_received"],
        "properties": {
            "invoice_id": {"type": "string"},
            "amount_received": {"type": "number"},
            "tds_deducted": {"type": "number"},
            "payment_date": {"type": "string"},
            "payment_mode": {"type": "string"},
            "reference_number": {"type": "string"},
        },
    },
    "invoices.payments",
)
def _record_payment(user, args):
    inv = Invoice.objects.get(pk=args["invoice_id"])
    pmt = InvoicePayment.objects.create(
        invoice=inv,
        payment_date=_d(args.get("payment_date"), date.today()),
        amount_received=_dec(args["amount_received"]),
        tds_deducted=_dec(args.get("tds_deducted"), "0"),
        payment_mode=args.get("payment_mode", InvoicePayment.PaymentMode.NEFT),
        reference_number=args.get("reference_number", ""),
        recorded_by=user,
    )
    sync_checklist_for_invoice_payment(pmt)
    inv.refresh_from_db()
    return _serialize_doc(inv)


@register_tool(
    "send_invoice_email",
    "Queue invoice PDF email to client via Celery.",
    {
        "type": "object",
        "required": ["invoice_id"],
        "properties": {"invoice_id": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
    },
    "invoices.send",
)
def _send_invoice(user, args):
    inv = Invoice.objects.select_related("client").get(pk=args["invoice_id"])
    company = CompanySettings.load()
    send_document_email_task.delay(
        doc_type="INVOICE",
        doc_id=str(inv.pk),
        to_email=inv.client.email,
        cc_emails=inv.client.cc_emails,
        subject=args.get("subject") or f"Invoice {inv.number} from {company.company_name}",
        body=args.get("body") or f"Please find attached Invoice {inv.number}.",
        sent_by_id=user.pk,
    )
    if inv.status == Invoice.Status.DRAFT:
        inv.status = Invoice.Status.SENT
    inv.sent_at = timezone.now()
    inv.save(update_fields=["status", "sent_at", "updated_at"])
    return {"queued": True, "invoice": inv.number, "to": inv.client.email}


@register_tool(
    "send_payment_reminders",
    "Trigger daily payment reminders check right now.",
    {"type": "object", "properties": {}},
    "invoices.send",
)
def _trigger_reminders(user, args):
    return send_payment_reminders_task()


@register_tool(
    "list_recurring_schedules",
    "List recurring invoice schedules.",
    {"type": "object", "properties": {}},
    "recurring.view",
)
def _list_recurring(user, args):
    return [
        {
            "id": s.pk,
            "template_invoice": s.template_invoice.number,
            "client": str(s.template_invoice.client),
            "frequency": s.frequency,
            "next_run_date": str(s.next_run_date),
            "delivery_mode": s.delivery_mode,
            "status": s.status,
            "occurrences_generated": s.occurrences_generated,
        }
        for s in RecurringInvoiceSchedule.objects.select_related("template_invoice", "template_invoice__client")
    ]


@register_tool(
    "trigger_recurring_invoice_now",
    "Immediately generate the next invoice from a recurring schedule.",
    {"type": "object", "required": ["schedule_id"], "properties": {"schedule_id": {"type": "integer"}}},
    "recurring.write",
)
def _trigger_recurring(user, args):
    sched = RecurringInvoiceSchedule.objects.get(pk=args["schedule_id"])
    return _serialize_doc(generate_recurring_invoice(sched, run_date=date.today()), include_items=True)


@register_tool(
    "pause_recurring_schedule",
    "Pause an active recurring invoice schedule.",
    {"type": "object", "required": ["schedule_id"], "properties": {"schedule_id": {"type": "integer"}}},
    "recurring.write",
)
def _pause_recurring(user, args):
    sched = RecurringInvoiceSchedule.objects.get(pk=args["schedule_id"])
    sched.status = RecurringInvoiceSchedule.Status.PAUSED
    sched.save(update_fields=["status", "updated_at"])
    return {"id": sched.pk, "status": sched.status}


@register_tool(
    "resume_recurring_schedule",
    "Resume a paused recurring invoice schedule.",
    {"type": "object", "required": ["schedule_id"], "properties": {"schedule_id": {"type": "integer"}}},
    "recurring.write",
)
def _resume_recurring(user, args):
    sched = RecurringInvoiceSchedule.objects.get(pk=args["schedule_id"])
    sched.status = RecurringInvoiceSchedule.Status.ACTIVE
    sched.save(update_fields=["status", "updated_at"])
    return {"id": sched.pk, "status": sched.status}


# ===================== VENDORS =====================
@register_tool(
    "list_vendors",
    "List vendors.",
    {"type": "object", "properties": {}},
    "vendors.view",
)
def _list_vendors(user, args):
    return [
        {
            "id": v.pk,
            "name": v.name,
            "gstin": v.gstin,
            "category": v.category,
            "default_tds_section": v.default_tds_section,
            "default_tds_rate": str(v.default_tds_rate),
        }
        for v in Vendor.objects.all()[:100]
    ]


@register_tool(
    "create_vendor",
    "Create a new vendor.",
    {
        "type": "object",
        "required": ["name"],
        "properties": {
            "name": {"type": "string"},
            "email": {"type": "string"},
            "gstin": {"type": "string"},
            "default_tds_section": {"type": "string"},
            "default_tds_rate": {"type": "number"},
        },
    },
    "vendors.write",
)
def _create_vendor(user, args):
    v = Vendor.objects.create(
        name=args["name"],
        email=args.get("email", ""),
        gstin=args.get("gstin", ""),
        default_tds_section=args.get("default_tds_section", "NONE"),
        default_tds_rate=_dec(args.get("default_tds_rate"), "0"),
        created_by=user,
    )
    return {"id": v.pk, "name": v.name}


@register_tool(
    "list_vendor_payments",
    "List vendor bills and payments with GST ITC and TDS.",
    {"type": "object", "properties": {}},
    "vendor_payments.view",
)
def _list_vps(user, args):
    return [
        {
            "id": p.pk,
            "vendor": str(p.vendor),
            "bill_number": p.bill_number,
            "bill_date": str(p.bill_date),
            "total_bill_inr": str(p.total_bill_inr),
            "tds_amount": str(p.tds_amount),
            "net_payable": str(p.net_payable),
            "status": p.status,
        }
        for p in VendorPayment.objects.select_related("vendor")[:100]
    ]


@register_tool(
    "create_vendor_payment",
    "Record a vendor bill/payment with GST ITC and TDS deduction.",
    {
        "type": "object",
        "required": ["vendor_id", "bill_number", "taxable_amount"],
        "properties": {
            "vendor_id": {"type": "integer"},
            "bill_number": {"type": "string"},
            "bill_date": {"type": "string"},
            "currency_code": {"type": "string"},
            "taxable_amount": {"type": "number"},
            "cgst_amount": {"type": "number"},
            "sgst_amount": {"type": "number"},
            "igst_amount": {"type": "number"},
            "tds_rate": {"type": "number"},
            "status": {"type": "string"},
        },
    },
    "vendor_payments.write",
)
def _create_vp(user, args):
    vendor = Vendor.objects.get(pk=args["vendor_id"])
    currency = Currency.objects.get(code=(args.get("currency_code") or "INR").upper())
    vp = VendorPayment.objects.create(
        vendor=vendor,
        bill_number=args["bill_number"],
        bill_date=_d(args.get("bill_date"), date.today()),
        currency=currency,
        exchange_rate_to_inr=get_latest_rate_to_inr(currency.code),
        taxable_amount=_dec(args["taxable_amount"]),
        cgst_amount=_dec(args.get("cgst_amount"), "0"),
        sgst_amount=_dec(args.get("sgst_amount"), "0"),
        igst_amount=_dec(args.get("igst_amount"), "0"),
        tds_section=vendor.default_tds_section,
        tds_rate=_dec(args.get("tds_rate"), str(vendor.default_tds_rate)),
        status=args.get("status", VendorPayment.Status.PENDING),
        created_by=user,
    )
    sync_checklist_for_vendor_payment(vp)
    return {
        "id": vp.pk,
        "bill_number": vp.bill_number,
        "total_bill_inr": str(vp.total_bill_inr),
        "net_payable": str(vp.net_payable),
    }


# ===================== ACCOUNTS CHECKLIST =====================
@register_tool(
    "list_checklist_items",
    "List Accounts Checklist items (GST & TDS filing/26AS verification status for all payments received and made).",
    {"type": "object", "properties": {"direction": {"type": "string"}, "pending_only": {"type": "boolean"}}},
    "checklist.view",
)
def _list_checklist(user, args):
    qs = ChecklistItem.objects.all()
    if args.get("direction"):
        qs = qs.filter(direction=args["direction"])
    if args.get("pending_only"):
        qs = qs.filter(gst_status="PENDING") | qs.filter(tds_status="PENDING")
    return [
        {
            "id": i.pk,
            "direction": i.direction,
            "document_number": i.document_number,
            "party_name": i.party_name,
            "period": i.period_label,
            "gst_amount_inr": str(i.gst_amount_inr),
            "gst_status": i.gst_status,
            "gst_reference": i.gst_reference,
            "tds_amount_inr": str(i.tds_amount_inr),
            "tds_status": i.tds_status,
            "tds_reference": i.tds_reference,
        }
        for i in qs[:100]
    ]


@register_tool(
    "update_checklist_item",
    "Update GST/TDS filing status, reference, or notes on an Accounts Checklist item.",
    {
        "type": "object",
        "required": ["item_id"],
        "properties": {
            "item_id": {"type": "integer"},
            "gst_status": {"type": "string"},
            "gst_reference": {"type": "string"},
            "tds_status": {"type": "string"},
            "tds_reference": {"type": "string"},
            "notes": {"type": "string"},
        },
    },
    "checklist.write",
)
def _update_checklist(user, args):
    item = ChecklistItem.objects.get(pk=args["item_id"])
    for f in ("gst_status", "gst_reference", "tds_status", "tds_reference", "notes"):
        if f in args:
            setattr(item, f, args[f])
    item.updated_by = user
    item.save()
    return {"id": item.pk, "gst_status": item.gst_status, "tds_status": item.tds_status}


@register_tool(
    "sync_checklist_items",
    "Sync all invoices and vendor payments into the Accounts Checklist.",
    {"type": "object", "properties": {}},
    "checklist.write",
)
def _sync_checklist(user, args):
    return sync_all_checklist_items()


# ===================== DOCUMENTATION =====================
@register_tool(
    "list_documents",
    "List monthly bank account statements and finance documents (CEO & CA).",
    {"type": "object", "properties": {"category": {"type": "string"}, "financial_year": {"type": "string"}}},
    "documents.view",
)
def _list_docs(user, args):
    qs = FinanceDocument.objects.select_related("uploaded_by")
    if args.get("category"):
        qs = qs.filter(category=args["category"])
    if args.get("financial_year"):
        qs = qs.filter(financial_year=args["financial_year"])
    return [
        {
            "id": d.pk,
            "title": d.title,
            "category": d.category,
            "bank_account_label": d.bank_account_label,
            "period": d.period_label,
            "financial_year": d.financial_year,
            "filename": d.filename,
            "uploaded_by": d.uploaded_by.username,
        }
        for d in qs[:100]
    ]


@register_tool(
    "delete_document",
    "Delete a finance document (CEO & CA).",
    {"type": "object", "required": ["document_id"], "properties": {"document_id": {"type": "integer"}}},
    "documents.delete",
)
def _delete_doc(user, args):
    doc = FinanceDocument.objects.get(pk=args["document_id"])
    if doc.file:
        doc.file.delete(save=False)
    doc.delete()
    return {"deleted": True}


# ===================== REPORTS =====================
@register_tool(
    "get_gstr1_report",
    "Generate GSTR-1 summary report for a date range.",
    {
        "type": "object",
        "required": ["start_date", "end_date"],
        "properties": {"start_date": {"type": "string"}, "end_date": {"type": "string"}},
    },
    "reports.view",
)
def _rep_gstr1(user, args):
    return build_gstr1_report(_d(args["start_date"]), _d(args["end_date"]))


@register_tool(
    "get_gstr3b_report",
    "Generate GSTR-3B summary (outward tax vs vendor ITC) for a date range.",
    {
        "type": "object",
        "required": ["start_date", "end_date"],
        "properties": {"start_date": {"type": "string"}, "end_date": {"type": "string"}},
    },
    "reports.view",
)
def _rep_gstr3b(user, args):
    return build_gstr3b_report(_d(args["start_date"]), _d(args["end_date"]))


@register_tool(
    "get_monthly_report",
    "Generate monthly financial & GST/TDS report.",
    {
        "type": "object",
        "required": ["year", "month"],
        "properties": {"year": {"type": "integer"}, "month": {"type": "integer"}},
    },
    "reports.view",
)
def _rep_monthly(user, args):
    return build_monthly_report(int(args["year"]), int(args["month"]))


@register_tool(
    "get_quarterly_report",
    "Generate Indian FY quarterly financial report (Q1=Apr-Jun..Q4=Jan-Mar).",
    {
        "type": "object",
        "required": ["quarter"],
        "properties": {"fy": {"type": "string"}, "quarter": {"type": "integer"}},
    },
    "reports.view",
)
def _rep_quarterly(user, args):
    return build_quarterly_report(args.get("fy") or get_indian_fy(), int(args["quarter"]))


# ===================== USERS & EMAIL LOGS =====================
@register_tool(
    "list_users",
    "List application users and roles (CEO only).",
    {"type": "object", "properties": {}},
    "users.manage",
)
def _list_users(user, args):
    return [
        {"id": u.pk, "username": u.username, "email": u.email, "role": u.role, "is_active": u.is_active}
        for u in User.objects.all()
    ]


@register_tool(
    "list_email_logs",
    "List recent outgoing email logs.",
    {"type": "object", "properties": {}},
    "emails.view",
)
def _list_emails(user, args):
    qs = EmailLog.objects.all()
    if user.is_sales:
        qs = qs.filter(sent_by=user)
    return [
        {
            "id": e.pk,
            "type": e.email_type,
            "document": e.document_number,
            "recipient": e.recipient,
            "status": e.status,
            "sent_at": str(e.sent_at or ""),
        }
        for e in qs[:50]
    ]


# ===================== ARCHIVE CLIENT & PAYMENTS RECEIVED =====================
@register_tool(
    "archive_client",
    "Archive a client so it is hidden from the active client list and new document dropdowns.",
    {"type": "object", "required": ["client_id"], "properties": {"client_id": {"type": "integer"}}},
    "clients.write",
)
def _archive_client(user, args):
    client = scope_queryset(user, Client.objects.all()).get(pk=args["client_id"])
    client.is_active = False
    client.save(update_fields=["is_active"])
    return _serialize_client(client)


@register_tool(
    "unarchive_client",
    "Restore an archived client back to the active client list.",
    {"type": "object", "required": ["client_id"], "properties": {"client_id": {"type": "integer"}}},
    "clients.write",
)
def _unarchive_client(user, args):
    client = scope_queryset(user, Client.objects.all()).get(pk=args["client_id"])
    client.is_active = True
    client.save(update_fields=["is_active"])
    return _serialize_client(client)


@register_tool(
    "list_payments_received",
    "List invoices for which cash payment or TDS has been received.",
    {"type": "object", "properties": {"limit": {"type": "integer"}}},
    "invoices.view",
)
def _list_payments_received(user, args):
    from django.db.models import Q

    limit = min(int(args.get("limit") or 50), 200)
    qs = (
        Invoice.objects.select_related("client", "currency")
        .filter(Q(amount_paid__gt=0) | Q(tds_deducted__gt=0))
        .order_by("-issue_date")[:limit]
    )
    return [_serialize_doc(inv) for inv in qs]
