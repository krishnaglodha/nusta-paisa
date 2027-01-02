import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
import responses
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client as DjangoClient
from django.urls import reverse

from apps.accounts.models import APIToken, User
from apps.billing.models import (
    Invoice,
    InvoiceItem,
    InvoicePayment,
    ProformaInvoice,
    Quotation,
    QuotationItem,
    RecurringInvoiceSchedule,
    TaxType,
)
from apps.billing.services.conversion import convert_proforma_to_invoice, convert_quotation_to_proforma
from apps.billing.services.pdf import render_document_pdf
from apps.billing.services.recurring import compute_next_run_date, generate_recurring_invoice
from apps.billing.services.tax import apply_document_totals, determine_tax_type
from apps.checklist.models import ChecklistItem
from apps.checklist.services import sync_checklist_for_invoice, sync_checklist_for_vendor_payment
from apps.clients.models import Client
from apps.core.models import CompanySettings, Currency, DocumentSequence
from apps.core.services.exchange_rate import ExchangeRateError, fetch_and_store_rates
from apps.core.services.numbering import get_indian_fy, next_document_number
from apps.documents.models import FinanceDocument
from apps.notifications.models import EmailLog
from apps.notifications.tasks import send_payment_reminders_task
from apps.reports.services.exporters import export_report_csv, export_report_pdf, export_report_xlsx
from apps.reports.services.financial import build_monthly_report, build_quarterly_report
from apps.reports.services.gst import build_gstr1_report, build_gstr3b_report
from apps.vendors.models import Vendor, VendorPayment


@pytest.fixture
def base_setup(db):
    company = CompanySettings.load()
    company.company_name = "Test IT Pvt Ltd"
    company.state_code = "27"
    company.gstin = "27AABCN1234F1Z5"
    company.lut_number = "LUT2026-27"
    company.save()

    inr = Currency.objects.create(
        code="INR", name="Indian Rupee", symbol="₹", is_base=True, fallback_rate_to_inr=Decimal("1")
    )
    usd = Currency.objects.create(code="USD", name="US Dollar", symbol="$", fallback_rate_to_inr=Decimal("84"))
    eur = Currency.objects.create(code="EUR", name="Euro", symbol="€", fallback_rate_to_inr=Decimal("91"))

    ceo = User.objects.create_user("ceo_t", "ceo@t.local", "pass12345", role=User.Role.CEO)
    ca = User.objects.create_user("ca_t", "ca@t.local", "pass12345", role=User.Role.CA)
    vm = User.objects.create_user("vm_t", "vm@t.local", "pass12345", role=User.Role.VENDOR_MANAGER)
    sales_a = User.objects.create_user("sales_a", "sa@t.local", "pass12345", role=User.Role.SALES)
    sales_b = User.objects.create_user("sales_b", "sb@t.local", "pass12345", role=User.Role.SALES)

    c_intra = Client.objects.create(
        name="Pune Client",
        email="p@c.in",
        currency=inr,
        gst_treatment=Client.GSTTreatment.REGISTERED_REGULAR,
        state_code="27",
        gstin="27AAECS4567D1Z2",
        country="India",
        default_tds_rate=Decimal("10.00"),
        created_by=sales_a,
    )
    c_inter = Client.objects.create(
        name="BLR Client",
        email="b@c.in",
        currency=inr,
        gst_treatment=Client.GSTTreatment.REGISTERED_REGULAR,
        state_code="29",
        gstin="29AABFI9876K1Z9",
        country="India",
        created_by=sales_b,
    )
    c_exp = Client.objects.create(
        name="US Client",
        email="u@c.com",
        currency=usd,
        gst_treatment=Client.GSTTreatment.EXPORT_LUT,
        country="United States",
        created_by=ceo,
    )
    return {
        "company": company,
        "inr": inr,
        "usd": usd,
        "eur": eur,
        "ceo": ceo,
        "ca": ca,
        "vm": vm,
        "sales_a": sales_a,
        "sales_b": sales_b,
        "c_intra": c_intra,
        "c_inter": c_inter,
        "c_exp": c_exp,
    }


def test_indian_fy_and_atomic_numbering(base_setup):
    assert get_indian_fy(date(2027, 1, 1)) == "2026-27"
    assert get_indian_fy(date(2027, 3, 31)) == "2026-27"
    assert get_indian_fy(date(2027, 4, 1)) == "2027-28"
    n1 = next_document_number(DocumentSequence.DocType.INVOICE, date(2027, 1, 1))
    n2 = next_document_number(DocumentSequence.DocType.INVOICE, date(2027, 1, 5))
    n3 = next_document_number(DocumentSequence.DocType.INVOICE, date(2027, 4, 2))
    assert n1 == "INV/2026-27/001"
    assert n2 == "INV/2026-27/002"
    assert n3 == "INV/2027-28/001"


@responses.activate
def test_exchange_rate_api_v6_cross_rates(base_setup, settings):
    settings.EXCHANGE_RATE_API_BASE_URL = "https://v6.exchangerate-api.com/v6"
    settings.EXCHANGE_RATE_API_KEY = "testkey123"
    settings.EXCHANGE_RATE_BASE_CURRENCY = "USD"
    responses.add(
        responses.GET,
        "https://v6.exchangerate-api.com/v6/testkey123/latest/USD",
        json={
            "result": "success",
            "time_last_update_utc": "Fri, 01 Jan 2027 00:00:01 +0000",
            "conversion_rates": {"USD": 1, "INR": 85.0, "EUR": 0.92},
        },
        status=200,
    )
    res = fetch_and_store_rates()
    assert res["base_currency"] == "USD"
    assert base_setup["inr"].latest_rate_to_inr == Decimal("1.000000")
    assert base_setup["usd"].latest_rate_to_inr == Decimal("85.000000")
    assert base_setup["eur"].latest_rate_to_inr == Decimal("92.391304")

    settings.EXCHANGE_RATE_API_KEY = ""
    with pytest.raises(ExchangeRateError):
        fetch_and_store_rates()


def test_gst_engine_and_lifecycle_and_pdf(base_setup):
    comp = base_setup["company"]
    assert determine_tax_type(comp.state_code, base_setup["c_intra"]) == TaxType.CGST_SGST
    assert determine_tax_type(comp.state_code, base_setup["c_inter"]) == TaxType.IGST
    assert determine_tax_type(comp.state_code, base_setup["c_exp"]) == TaxType.EXPORT_ZERO

    qt = Quotation.objects.create(
        number=next_document_number(DocumentSequence.DocType.QUOTATION, date(2027, 1, 1)),
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2027, 1, 1),
        valid_until=date(2027, 1, 31),
        tax_type=TaxType.CGST_SGST,
        created_by=base_setup["sales_a"],
    )
    QuotationItem.objects.create(
        quotation=qt, description="API Dev", quantity=1, unit_price=Decimal("100000"), gst_rate=Decimal("18")
    )
    apply_document_totals(qt, qt.items.all())
    qt.save()
    assert qt.cgst_total == Decimal("9000.00")
    assert qt.sgst_total == Decimal("9000.00")
    assert qt.grand_total == Decimal("118000.00")

    pi = convert_quotation_to_proforma(qt, base_setup["sales_a"])
    assert qt.status == Quotation.Status.CONVERTED
    assert pi.grand_total == Decimal("118000.00")

    inv = convert_proforma_to_invoice(pi, base_setup["ceo"])
    assert pi.status == ProformaInvoice.Status.CONVERTED
    assert inv.tds_amount == Decimal("10000.00")
    assert inv.net_receivable == Decimal("108000.00")

    # Partial then full settlement with TDS
    InvoicePayment.objects.create(
        invoice=inv, payment_date=date.today(), amount_received=Decimal("50000"), recorded_by=base_setup["ceo"]
    )
    inv.refresh_from_db()
    assert inv.status == Invoice.Status.PARTIALLY_PAID
    InvoicePayment.objects.create(
        invoice=inv,
        payment_date=date.today(),
        amount_received=Decimal("58000"),
        tds_deducted=Decimal("10000"),
        recorded_by=base_setup["ceo"],
    )
    inv.refresh_from_db()
    assert inv.status == Invoice.Status.PAID
    assert inv.balance_due == Decimal("0.00")

    pdf_bytes = render_document_pdf(inv, "invoice")
    assert pdf_bytes.startswith(b"%PDF-")


def test_recurring_invoices_rollover_and_idempotency(base_setup):
    assert compute_next_run_date(date(2026, 1, 31), RecurringInvoiceSchedule.Frequency.MONTHLY, anchor_day=31) == date(
        2026, 2, 28
    )
    assert compute_next_run_date(date(2026, 2, 28), RecurringInvoiceSchedule.Frequency.MONTHLY, anchor_day=31) == date(
        2026, 3, 31
    )

    tpl = Invoice.objects.create(
        number="INV/2026-27/900",
        client=base_setup["c_exp"],
        currency=base_setup["usd"],
        exchange_rate_to_inr=Decimal("84.000000"),
        issue_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        tax_type=TaxType.EXPORT_ZERO,
        status=Invoice.Status.SENT,
        created_by=base_setup["ceo"],
    )
    InvoiceItem.objects.create(
        invoice=tpl, description="Retainer", quantity=1, unit_price=Decimal("2000"), gst_rate=Decimal("0")
    )
    apply_document_totals(tpl, tpl.items.all())
    tpl.save()

    sched = RecurringInvoiceSchedule.objects.create(
        template_invoice=tpl,
        frequency=RecurringInvoiceSchedule.Frequency.MONTHLY,
        anchor_day=1,
        next_run_date=date(2027, 1, 1),
        max_occurrences=1,
        delivery_mode=RecurringInvoiceSchedule.DeliveryMode.SEND_EMAIL,
        refresh_fx_rate=False,
        payment_terms_days=30,
        created_by=base_setup["ceo"],
    )
    with patch("apps.notifications.tasks.send_document_email_task.delay"):
        gen1 = generate_recurring_invoice(sched, run_date=date(2027, 1, 1))
        gen2 = generate_recurring_invoice(sched, run_date=date(2027, 1, 1))
        assert gen1.pk == gen2.pk  # idempotent!
        assert gen1.status == Invoice.Status.SENT
        sched.refresh_from_db()
        assert sched.status == RecurringInvoiceSchedule.Status.COMPLETED
        assert sched.occurrences_generated == 1


def test_rbac_sales_scoping_checklist_and_documents(base_setup):
    client = DjangoClient()
    # Sales A cannot view Sales B's client
    client.force_login(base_setup["sales_a"])
    assert client.get(reverse("clients:detail", args=[base_setup["c_intra"].pk])).status_code == 200
    assert client.get(reverse("clients:detail", args=[base_setup["c_inter"].pk])).status_code == 404
    # Sales cannot access invoices, checklist, or documentation
    assert client.get(reverse("billing:invoice_list")).status_code == 403
    assert client.get(reverse("checklist:list")).status_code == 403
    assert client.get(reverse("documents:list")).status_code == 403

    # Vendor Manager cannot access documentation or checklist
    client.force_login(base_setup["vm"])
    assert client.get(reverse("vendors:vendor_list")).status_code == 200
    assert client.get(reverse("checklist:list")).status_code == 403
    assert client.get(reverse("documents:list")).status_code == 403

    # CA can upload & download documentation AND update accounts checklist!
    client.force_login(base_setup["ca"])
    assert client.get(reverse("checklist:list")).status_code == 200
    assert client.get(reverse("documents:list")).status_code == 200
    fake_pdf = SimpleUploadedFile("hdfc_dec_2026.pdf", b"%PDF-1.4 fake bank statement", content_type="application/pdf")
    resp = client.post(
        reverse("documents:create"),
        {
            "title": "HDFC Dec 2026",
            "category": FinanceDocument.Category.BANK_STATEMENT,
            "bank_account_label": "HDFC ****5678",
            "statement_month": 12,
            "statement_year": 2026,
            "file": fake_pdf,
        },
    )
    assert resp.status_code == 302
    doc = FinanceDocument.objects.get(title="HDFC Dec 2026")
    assert doc.uploaded_by == base_setup["ca"]
    assert doc.financial_year == "2026-27"
    assert client.get(reverse("documents:download", args=[doc.pk])).status_code == 200

    # CEO can also view & delete CA-uploaded document
    client.force_login(base_setup["ceo"])
    assert client.post(reverse("documents:delete", args=[doc.pk])).status_code == 302
    assert not FinanceDocument.objects.filter(pk=doc.pk).exists()


@responses.activate
def test_brevo_email_and_reports_and_exports(base_setup, settings):
    from apps.notifications.services.mailer import send_email_with_log

    settings.BREVO_API_KEY = "xkeysib-test-key"
    settings.BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
    responses.add(
        responses.POST,
        "https://api.brevo.com/v3/smtp/email",
        json={"messageId": "<abc@brevo>"},
        status=201,
    )
    log = send_email_with_log(
        email_type=EmailLog.EmailType.INVOICE,
        to_email="client@example.com",
        cc_emails="cc@example.com",
        subject="Test Brevo Invoice",
        body_text="Attached invoice",
        attachment=("INV_001.pdf", b"%PDF-1.4 sample", "application/pdf"),
    )
    assert log.status == EmailLog.Status.SENT
    sent_req = responses.calls[0].request
    assert sent_req.headers["api-key"] == "xkeysib-test-key"
    sent_json = json.loads(sent_req.body)
    assert sent_json["to"] == [{"email": "client@example.com"}]
    assert sent_json["cc"] == [{"email": "cc@example.com"}]
    assert sent_json["attachment"][0]["name"] == "INV_001.pdf"

    inv = Invoice.objects.create(
        number="INV/2026-27/700",
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2026, 12, 10),
        due_date=date(2026, 12, 25),
        tax_type=TaxType.CGST_SGST,
        tds_rate=Decimal("10"),
        status=Invoice.Status.SENT,
        created_by=base_setup["ceo"],
    )
    InvoiceItem.objects.create(
        invoice=inv, description="Consulting", quantity=1, unit_price=Decimal("50000"), gst_rate=Decimal("18")
    )
    apply_document_totals(inv, inv.items.all())
    inv.save()
    ci_inv = sync_checklist_for_invoice(inv)
    assert ci_inv.gst_status == ChecklistItem.GSTStatus.PENDING
    assert ci_inv.tds_status == ChecklistItem.TDSStatus.PENDING

    v = Vendor.objects.create(
        name="CloudCo",
        gstin="27AABCA1234E1Z1",
        default_tds_section="194C",
        default_tds_rate=Decimal("2"),
        created_by=base_setup["vm"],
    )
    vp = VendorPayment.objects.create(
        vendor=v,
        bill_number="B-001",
        bill_date=date(2026, 12, 12),
        currency=base_setup["inr"],
        taxable_amount=Decimal("20000"),
        cgst_amount=Decimal("1800"),
        sgst_amount=Decimal("1800"),
        tds_rate=Decimal("2"),
        status=VendorPayment.Status.PAID,
        created_by=base_setup["vm"],
    )
    ci_vp = sync_checklist_for_vendor_payment(vp)
    assert ci_vp.direction == ChecklistItem.Direction.PAYABLE

    g1 = build_gstr1_report(date(2026, 12, 1), date(2026, 12, 31))
    assert len(g1["b2b"]) == 1
    g3b = build_gstr3b_report(date(2026, 12, 1), date(2026, 12, 31))
    assert Decimal(g3b["net_tax_payable"]["total_net_inr"]) == Decimal("5400.00")  # 9000 - 3600 ITC

    m = build_monthly_report(2026, 12)
    q = build_quarterly_report("2026-27", 3)
    assert Decimal(m["summary"]["invoiced_inr"]) == Decimal("59000.00")
    assert Decimal(q["summary"]["vendor_spend_inr"]) == Decimal("23600.00")

    assert export_report_csv(g1, "g1").status_code == 200
    xlsx_resp = export_report_xlsx(g3b, "g3b")
    assert xlsx_resp.status_code == 200
    assert xlsx_resp.content[:2] == b"PK"
    pdf_resp = export_report_pdf(m, "m")
    assert pdf_resp.content.startswith(b"%PDF-")

    # Reminder idempotency
    with patch("apps.notifications.tasks.send_email_with_log") as mock_send:
        r1 = send_payment_reminders_task(today=date(2026, 12, 22))  # 3 days before due
        assert r1["reminders_sent"] == 1
        assert mock_send.call_count == 1
        EmailLog.objects.create(
            email_type=EmailLog.EmailType.REMINDER,
            recipient=inv.client.email,
            subject="x",
            reminder_key=f"INV-{inv.pk}:before-3:{inv.due_date}",
            status=EmailLog.Status.SENT,
        )
        r2 = send_payment_reminders_task(today=date(2026, 12, 22))
        assert r2["reminders_sent"] == 0


def test_mcp_streamable_http_auth_rbac_and_scoping(base_setup):
    client = DjangoClient()
    url = reverse("mcp_server:endpoint")

    # No token -> 401
    assert (
        client.post(
            url, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}), content_type="application/json"
        ).status_code
        == 401
    )

    _, ceo_tok = APIToken.generate(base_setup["ceo"], "CEO MCP")
    _, sales_tok = APIToken.generate(base_setup["sales_a"], "Sales MCP")

    def rpc(tok, method, params=None):
        return client.post(
            url,
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {tok}",
        )

    assert rpc(ceo_tok, "initialize").json()["result"]["serverInfo"]["name"] == "nusta-paisa"

    ceo_tools = {t["name"] for t in rpc(ceo_tok, "tools/list").json()["result"]["tools"]}
    sales_tools = {t["name"] for t in rpc(sales_tok, "tools/list").json()["result"]["tools"]}
    assert "create_invoice" in ceo_tools
    assert "list_checklist_items" in ceo_tools
    assert "create_invoice" not in sales_tools
    assert "list_clients" in sales_tools

    # Sales A cannot call CEO-only tool
    assert rpc(sales_tok, "tools/call", {"name": "list_invoices"}).status_code == 403

    # Sales A list_clients returns ONLY Sales A's client
    res = rpc(sales_tok, "tools/call", {"name": "list_clients"}).json()
    clients_data = json.loads(res["result"]["content"][0]["text"])
    assert [c["name"] for c in clients_data] == ["Pune Client"]


def test_multiple_company_bank_accounts(base_setup):
    from apps.core.models import CompanyBankAccount

    client = DjangoClient()
    client.force_login(base_setup["ca"])
    assert client.post(reverse("core:bank_account_create"), {}).status_code == 403

    client.force_login(base_setup["ceo"])
    r1 = client.post(
        reverse("core:bank_account_create"),
        {
            "label": "HDFC INR Main",
            "bank_name": "HDFC Bank",
            "account_holder_name": "Test IT Pvt Ltd",
            "account_number": "111122223333",
            "ifsc_code": "HDFC0000123",
            "currency": base_setup["inr"].pk,
            "is_active": True,
        },
    )
    assert r1.status_code == 302
    a1 = CompanyBankAccount.objects.get(label="HDFC INR Main")
    assert a1.is_default is True

    r2 = client.post(
        reverse("core:bank_account_create"),
        {
            "label": "ICICI USD EEFC",
            "bank_name": "ICICI Bank",
            "account_holder_name": "Test IT Pvt Ltd",
            "account_number": "999988887777",
            "swift_code": "ICICINBB",
            "currency": base_setup["usd"].pk,
            "is_default": True,
            "is_active": True,
        },
    )
    assert r2.status_code == 302
    a1.refresh_from_db()
    a2 = CompanyBankAccount.objects.get(label="ICICI USD EEFC")
    assert a2.is_default is True
    assert a1.is_default is False

    # Settings bank tab renders both accounts
    page = client.get("/settings/?tab=bank")
    assert page.status_code == 200
    assert b"HDFC INR Main" in page.content
    assert b"ICICI USD EEFC" in page.content

    # Delete default -> remaining active becomes default
    client.post(reverse("core:bank_account_delete", args=[a2.pk]))
    a1.refresh_from_db()
    assert a1.is_default is True

    # Invoice uses selected bank account on PDF
    inv = Invoice.objects.create(
        number="INV/2026-27/888",
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2027, 1, 1),
        due_date=date(2027, 1, 31),
        tax_type=TaxType.CGST_SGST,
        bank_account=a1,
        created_by=base_setup["ceo"],
    )
    InvoiceItem.objects.create(
        invoice=inv, description="Audit", quantity=1, unit_price=Decimal("1000"), gst_rate=Decimal("18")
    )
    apply_document_totals(inv, inv.items.all())
    inv.save()
    assert render_document_pdf(inv, "invoice").startswith(b"%PDF-")

    # Assigning a receiving bank account while creating a client
    cr = client.post(
        reverse("clients:create"),
        {
            "name": "EU Design Co",
            "email": "ap@eudesign.eu",
            "country": "Germany",
            "currency": base_setup["eur"].pk,
            "default_bank_account": a1.pk,
            "gst_treatment": Client.GSTTreatment.EXPORT_LUT,
            "default_tds_rate": "0.00",
            "is_active": True,
        },
    )
    assert cr.status_code == 302
    eu_client = Client.objects.get(name="EU Design Co")
    assert eu_client.default_bank_account == a1
    meta = client.get(reverse("billing:client_meta", args=[eu_client.pk])).json()
    assert meta["bank_account_id"] == a1.pk
    detail_html = client.get(reverse("clients:detail", args=[eu_client.pk])).content
    assert b"HDFC INR Main" in detail_html


def test_rich_text_sanitizer_and_markdown_rendering():
    from apps.core.services.richtext import render_rich_text

    # Strips dangerous scripts/handlers while preserving safe formatting
    cleaned = str(
        render_rich_text(
            '<p><strong>Scope</strong></p><script>alert(1)</script><a href="javascript:alert(2)">bad</a><ul><li>Item 1</li></ul>'
        )
    )
    assert "<strong>Scope</strong>" in cleaned
    assert "<li>Item 1</li>" in cleaned
    assert "<script" not in cleaned
    assert "javascript:" not in cleaned

    # Converts CSV markdown bullets & tables automatically
    md = render_rich_text("**Support**\n* Patch updates\n| Month | Hours |\n| ----- | ----- |\n| Dec | 29 |")
    md_s = str(md)
    assert "<strong>Support</strong>" in md_s
    assert "<li>Patch updates</li>" in md_s
    assert "<table>" in md_s
    assert "<td>29</td>" in md_s


def test_pdf_terms_footer_and_bottom_marketing(base_setup):
    from django.template.loader import render_to_string

    comp = base_setup["company"]
    comp.bottom_marketing = (
        '<p><strong>Special Offer:</strong> Visit <a href="https://rottengrapes.tech">our site</a>!</p>'
    )
    comp.default_terms = "Pay within 7 days."
    comp.save()

    inv = Invoice.objects.create(
        number="INV/2026-27/999",
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2027, 1, 1),
        due_date=date(2027, 1, 8),
        tax_type=TaxType.CGST_SGST,
        terms="Custom net-7 terms.",
        created_by=base_setup["ceo"],
    )
    pdf_html = render_to_string(
        "billing/pdf/document.html",
        {
            "doc": inv,
            "doc_kind": "invoice",
            "doc_title": "TAX INVOICE",
            "company": comp,
            "bank": None,
            "logo_url": None,
            "signature_url": "file:///tmp/sig.png",
            "amount_in_words": "Zero Only",
            "items": [],
        },
    )
    assert "file:///tmp/sig.png" in pdf_html
    assert "Authorized Signatory" in pdf_html
    footer_idx = pdf_html.index('class="footer"')
    assert pdf_html.index("Custom net-7 terms.") > footer_idx
    assert pdf_html.index("Special Offer:") > footer_idx
    assert render_document_pdf(inv, "invoice").startswith(b"%PDF-")

    email_html = render_to_string(
        "emails/document_email.html",
        {
            "company": comp,
            "doc": inv,
            "body": "Please find attached.",
            "subject": "Invoice",
        },
    )
    assert "Special Offer:" in email_html
    assert "https://rottengrapes.tech" in email_html


def test_bulk_invoice_actions_and_rbac(base_setup):
    client = DjangoClient()
    inv1 = Invoice.objects.create(
        number="INV/2026-27/B01",
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2027, 1, 1),
        due_date=date(2027, 1, 15),
        tax_type=TaxType.CGST_SGST,
        status=Invoice.Status.DRAFT,
        created_by=base_setup["ceo"],
    )
    inv2 = Invoice.objects.create(
        number="INV/2026-27/B02",
        client=base_setup["c_inter"],
        currency=base_setup["inr"],
        issue_date=date(2027, 1, 2),
        due_date=date(2027, 1, 16),
        tax_type=TaxType.IGST,
        status=Invoice.Status.SENT,
        created_by=base_setup["ceo"],
    )
    bulk_url = reverse("billing:invoice_bulk_action")

    # CA can export CSV, cannot delete or send email
    client.force_login(base_setup["ca"])
    csv_resp = client.post(bulk_url, {"action": "export_csv", "selected_ids": [inv1.pk, inv2.pk]})
    assert csv_resp.status_code == 200
    assert b"INV/2026-27/B01" in csv_resp.content
    assert b"INV/2026-27/B02" in csv_resp.content
    assert client.post(bulk_url, {"action": "delete", "selected_ids": [inv1.pk]}).status_code == 403
    assert client.post(bulk_url, {"action": "send_email", "selected_ids": [inv1.pk]}).status_code == 403

    # CEO can select-all matching filter for CSV
    client.force_login(base_setup["ceo"])
    csv_filtered = client.post(bulk_url, {"action": "export_csv", "select_all_matching": "1", "status": "DRAFT"})
    assert b"INV/2026-27/B01" in csv_filtered.content
    assert b"INV/2026-27/B02" not in csv_filtered.content

    # CEO bulk send email queues Celery task & flips DRAFT -> SENT
    with patch("apps.notifications.tasks.send_document_email_task.delay") as mock_delay:
        sr = client.post(bulk_url, {"action": "send_email", "selected_ids": [inv1.pk, inv2.pk]})
        assert sr.status_code == 302
        assert mock_delay.call_count == 2
    inv1.refresh_from_db()
    assert inv1.status == Invoice.Status.SENT

    # CEO bulk delete removes both
    dr = client.post(bulk_url, {"action": "delete", "selected_ids": [inv1.pk, inv2.pk]})
    assert dr.status_code == 302
    assert not Invoice.objects.filter(pk__in=[inv1.pk, inv2.pk]).exists()


def test_invoice_uuid_pk_and_public_share_link(base_setup):
    import uuid

    inv = Invoice.objects.create(
        number=next_document_number(DocumentSequence.DocType.INVOICE, date(2027, 1, 1)),
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2027, 1, 1),
        due_date=date(2027, 1, 15),
        tax_type=TaxType.CGST_SGST,
        status=Invoice.Status.SENT,
        created_by=base_setup["ceo"],
    )
    assert isinstance(inv.pk, uuid.UUID)

    anon = DjangoClient()  # unauthenticated client
    r_html = anon.get(reverse("public_invoice", args=[inv.pk]))
    assert r_html.status_code == 200
    assert inv.number.encode() in r_html.content
    assert b"Save as PDF" in r_html.content
    assert b"GIS Solutions" in r_html.content

    r_pdf = anon.get(reverse("public_invoice_pdf", args=[inv.pk]))
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF-")

    assert anon.get(reverse("public_invoice", args=[uuid.uuid4()])).status_code == 404


def test_custom_dashboards_profit_multicurrency_and_isolation(base_setup):
    from apps.dashboards.models import CustomDashboard, DashboardWidget
    from apps.dashboards.services import compute_widget_data

    ceo = base_setup["ceo"]
    sales_a = base_setup["sales_a"]
    c_intra = base_setup["c_intra"]
    c_exp = base_setup["c_exp"]

    # Create sample INR invoice (paid 80k) + USD invoice ($2000)
    inv_inr = Invoice.objects.create(
        number="INV/D-01",
        client=c_intra,
        currency=base_setup["inr"],
        issue_date=date(2026, 12, 5),
        due_date=date(2026, 12, 20),
        tax_type=TaxType.CGST_SGST,
        status=Invoice.Status.SENT,
        created_by=ceo,
    )
    InvoiceItem.objects.create(
        invoice=inv_inr, description="Dev", quantity=1, unit_price=Decimal("100000"), gst_rate=Decimal("18")
    )
    apply_document_totals(inv_inr, inv_inr.items.all())
    inv_inr.save()
    InvoicePayment.objects.create(
        invoice=inv_inr, payment_date=date(2026, 12, 10), amount_received=Decimal("80000"), recorded_by=ceo
    )

    inv_usd = Invoice.objects.create(
        number="INV/D-02",
        client=c_exp,
        currency=base_setup["usd"],
        exchange_rate_to_inr=Decimal("90"),
        issue_date=date(2026, 12, 6),
        due_date=date(2026, 12, 21),
        tax_type=TaxType.EXPORT_ZERO,
        status=Invoice.Status.SENT,
        created_by=ceo,
    )
    InvoiceItem.objects.create(
        invoice=inv_usd, description="Export", quantity=1, unit_price=Decimal("2000"), gst_rate=Decimal("0")
    )
    apply_document_totals(inv_usd, inv_usd.items.all())
    inv_usd.save()

    # Vendor payment tagged to c_intra (25k) + vendor payment untagged for selected vendor (10k)
    v_dev = Vendor.objects.create(name="ContractorA", created_by=base_setup["vm"])
    v_tag = Vendor.objects.create(name="CloudB", created_by=base_setup["vm"])
    VendorPayment.objects.create(
        vendor=v_dev,
        bill_number="VB-1",
        bill_date=date(2026, 12, 8),
        currency=base_setup["inr"],
        taxable_amount=Decimal("10000"),
        status=VendorPayment.Status.PAID,
        created_by=base_setup["vm"],
    )
    VendorPayment.objects.create(
        vendor=v_tag,
        client=c_intra,
        bill_number="VB-2",
        bill_date=date(2026, 12, 9),
        currency=base_setup["inr"],
        taxable_amount=Decimal("25000"),
        status=VendorPayment.Status.PAID,
        created_by=base_setup["vm"],
    )

    dash = CustomDashboard.objects.create(name="Client P&L", created_by=ceo)
    w_profit = DashboardWidget.objects.create(
        dashboard=dash,
        title="Profit",
        widget_type=DashboardWidget.WidgetType.PROFIT,
        data_source=DashboardWidget.DataSource.PROFIT,
    )
    w_profit.clients.add(c_intra)
    w_profit.vendors.add(v_dev)
    p_data = compute_widget_data(ceo, w_profit)
    assert p_data["kind"] == "profit"
    inr_row = next(r for r in p_data["rows"] if r["currency"] == "INR")
    assert Decimal(inr_row["received"]) == Decimal("80000.00")
    assert Decimal(inr_row["expense"]) == Decimal("35000.00")  # 10k vendor + 25k client-tagged!
    assert Decimal(inr_row["profit"]) == Decimal("45000.00")

    # International non-INR bar chart keeps USD separate (NOT converted to INR)
    w_intl = DashboardWidget.objects.create(
        dashboard=dash,
        title="Intl Sales",
        widget_type=DashboardWidget.WidgetType.BAR,
        data_source=DashboardWidget.DataSource.INVOICE,
        metric=DashboardWidget.Metric.SUM_TOTAL,
        group_by=DashboardWidget.GroupBy.MONTH,
        currency_mode=DashboardWidget.CurrencyMode.NON_INR,
    )
    intl_data = compute_widget_data(ceo, w_intl)
    assert intl_data["kind"] == "chart"
    assert len(intl_data["datasets"]) == 1
    assert "USD" in intl_data["datasets"][0]["label"]
    assert intl_data["datasets"][0]["data"] == [2000.0]

    # Table CSV export + Home rename + Personal dashboard isolation
    w_tbl = DashboardWidget.objects.create(
        dashboard=dash,
        title="Invoice Table",
        widget_type=DashboardWidget.WidgetType.TABLE,
        data_source=DashboardWidget.DataSource.INVOICE,
        currency_mode=DashboardWidget.CurrencyMode.NON_INR,
    )
    client = DjangoClient()
    client.force_login(ceo)
    assert b"Home" in client.get("/").content
    assert client.get(reverse("dashboards:detail", args=[dash.pk])).status_code == 200
    csv_resp = client.get(reverse("dashboards:widget_export_csv", args=[dash.pk, w_tbl.pk]))
    assert csv_resp.status_code == 200
    assert b"INV/D-02" in csv_resp.content
    assert b"INV/D-01" not in csv_resp.content

    # Another user CANNOT view CEO's personal dashboard (404)
    client.force_login(sales_a)
    assert client.get(reverse("dashboards:detail", args=[dash.pk])).status_code == 404


def test_passwordless_user_invite_link_flow(base_setup):
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    client = DjangoClient()
    client.force_login(base_setup["ceo"])

    with patch("apps.notifications.tasks.send_user_invite_email_task.delay") as mock_invite:
        resp = client.post(
            reverse("accounts:user_create"),
            {
                "username": "invited_ca",
                "first_name": "Neha",
                "last_name": "Sharma",
                "email": "neha@example.com",
                "role": User.Role.CA,
                "is_active": True,
            },
        )
        assert resp.status_code == 302
        assert mock_invite.call_count == 1
        invite_url = mock_invite.call_args.kwargs["invite_url"]

    new_user = User.objects.get(username="invited_ca")
    assert not new_user.has_usable_password()
    assert b"Invite Pending" in client.get(reverse("accounts:user_list")).content

    # Invalid token fails cleanly
    bad_uid = urlsafe_base64_encode(force_bytes(new_user.pk))
    anon = DjangoClient()
    assert anon.get(reverse("accounts:set_password_invite", args=[bad_uid, "bad-token"])).status_code == 400

    # Valid invite link sets password and auto-invalidates link on reuse
    token = default_token_generator.make_token(new_user)
    valid_path = reverse("accounts:set_password_invite", args=[bad_uid, token])
    assert "/accounts/invite/" in invite_url
    assert anon.get(valid_path).status_code == 200
    set_resp = anon.post(valid_path, {"new_password1": "StrongPass@2027", "new_password2": "StrongPass@2027"})
    assert set_resp.status_code == 302

    new_user.refresh_from_db()
    assert new_user.has_usable_password()
    assert new_user.check_password("StrongPass@2027")
    # Reusing the same link now fails (one-time token)
    assert anon.get(valid_path).status_code == 400


def test_client_archive_and_restore(base_setup):
    from apps.mcp_server.tools import _list_clients

    client = DjangoClient()
    c_intra = base_setup["c_intra"]

    # CA cannot archive (no clients.write)
    client.force_login(base_setup["ca"])
    assert client.post(reverse("clients:archive", args=[c_intra.pk])).status_code == 403

    # CEO archives client -> hidden from default active list and new invoice dropdown
    client.force_login(base_setup["ceo"])
    resp_before = client.get(reverse("clients:list"))
    assert c_intra.name.encode() in resp_before.content

    arch_resp = client.post(reverse("clients:archive", args=[c_intra.pk]))
    assert arch_resp.status_code == 302
    c_intra.refresh_from_db()
    assert c_intra.is_active is False

    resp_active = client.get(reverse("clients:list"))
    assert c_intra not in list(resp_active.context["page_obj"].object_list)
    assert f"Client &#x27;{c_intra}&#x27; archived.".encode() in resp_active.content
    # Second GET after flash message is consumed has zero trace of the archived client
    assert c_intra.name.encode() not in client.get(reverse("clients:list")).content

    resp_archived = client.get(reverse("clients:list") + "?status=archived")
    assert c_intra in list(resp_archived.context["page_obj"].object_list)
    assert c_intra.name.encode() in resp_archived.content

    # Archived client excluded from new invoice client dropdown
    inv_resp = client.get(reverse("billing:invoice_create"))
    assert c_intra not in list(inv_resp.context["form"].fields["client"].queryset)

    # MCP list_clients excludes archived by default, includes when requested
    active_names = [c["name"] for c in _list_clients(base_setup["ceo"], {})]
    all_names = [c["name"] for c in _list_clients(base_setup["ceo"], {"include_archived": True})]
    assert c_intra.name not in active_names
    assert c_intra.name in all_names

    # Restore (unarchive) returns client to active list
    unarch_resp = client.post(reverse("clients:unarchive", args=[c_intra.pk]))
    assert unarch_resp.status_code == 302
    c_intra.refresh_from_db()
    assert c_intra.is_active is True
    assert c_intra.name.encode() in client.get(reverse("clients:list")).content


def test_converted_quotation_and_proforma_hidden_from_lists(base_setup):
    from apps.mcp_server.tools import _list_pis, _list_quotations

    client = DjangoClient()
    client.force_login(base_setup["ceo"])

    qt = Quotation.objects.create(
        number="QT/CONV/001",
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2026, 12, 1),
        valid_until=date(2026, 12, 31),
        tax_type=TaxType.CGST_SGST,
        created_by=base_setup["ceo"],
    )
    QuotationItem.objects.create(
        quotation=qt, description="GIS work", quantity=1, unit_price=Decimal("10000"), gst_rate=Decimal("18")
    )
    apply_document_totals(qt, qt.items.all())
    qt.save()

    # Visible in Quotations list before conversion
    assert qt in list(client.get(reverse("billing:quotation_list")).context["page_obj"].object_list)

    # Convert QT -> PI: disappears from active Quotations, appears in Proformas
    assert client.post(reverse("billing:quotation_to_proforma", args=[qt.pk])).status_code == 302
    qt.refresh_from_db()
    assert qt.status == Quotation.Status.CONVERTED
    assert qt not in list(client.get(reverse("billing:quotation_list")).context["page_obj"].object_list)
    assert qt in list(
        client.get(reverse("billing:quotation_list") + "?status=CONVERTED").context["page_obj"].object_list
    )
    assert qt.number not in [d["number"] for d in _list_quotations(base_setup["ceo"], {})]
    assert qt.number in [d["number"] for d in _list_quotations(base_setup["ceo"], {"include_converted": True})]

    pi = qt.proforma_invoices.first()
    assert pi in list(client.get(reverse("billing:proforma_list")).context["page_obj"].object_list)

    # Double-conversion blocked cleanly
    assert client.post(reverse("billing:quotation_to_proforma", args=[qt.pk])).status_code == 302
    assert qt.proforma_invoices.count() == 1

    # Convert PI -> INV: disappears from active Proformas, appears only in Invoices
    assert client.post(reverse("billing:proforma_to_invoice", args=[pi.pk])).status_code == 302
    pi.refresh_from_db()
    assert pi.status == ProformaInvoice.Status.CONVERTED
    assert pi not in list(client.get(reverse("billing:proforma_list")).context["page_obj"].object_list)
    assert pi in list(
        client.get(reverse("billing:proforma_list") + "?status=CONVERTED").context["page_obj"].object_list
    )
    assert pi.number not in [d["number"] for d in _list_pis(base_setup["ceo"], {})]
    assert pi.number in [d["number"] for d in _list_pis(base_setup["ceo"], {"include_converted": True})]

    # Client detail page only lists the final Invoice, not the converted QT/PI
    cd_resp = client.get(reverse("clients:detail", args=[base_setup["c_intra"].pk]))
    assert qt not in list(cd_resp.context["quotations"])
    assert pi not in list(cd_resp.context["proformas"])


def test_payments_received_tab(base_setup):
    client = DjangoClient()
    unpaid = Invoice.objects.create(
        number="INV/PAY/UNPAID",
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        tax_type=TaxType.CGST_SGST,
        created_by=base_setup["ceo"],
    )
    InvoiceItem.objects.create(
        invoice=unpaid, description="Unpaid", quantity=1, unit_price=Decimal("5000"), gst_rate=Decimal("18")
    )
    apply_document_totals(unpaid, unpaid.items.all())
    unpaid.save()

    paid = Invoice.objects.create(
        number="INV/PAY/PAID",
        client=base_setup["c_intra"],
        currency=base_setup["inr"],
        issue_date=date(2026, 12, 2),
        due_date=date(2026, 12, 31),
        tax_type=TaxType.CGST_SGST,
        created_by=base_setup["ceo"],
    )
    InvoiceItem.objects.create(
        invoice=paid, description="Paid", quantity=1, unit_price=Decimal("10000"), gst_rate=Decimal("18")
    )
    apply_document_totals(paid, paid.items.all())
    paid.save()
    InvoicePayment.objects.create(
        invoice=paid,
        payment_date=date(2026, 12, 10),
        amount_received=Decimal("10800"),
        tds_deducted=Decimal("1000"),
        payment_mode=InvoicePayment.PaymentMode.NEFT,
        reference_number="UTR-TEST-01",
        recorded_by=base_setup["ceo"],
    )

    # Sales cannot view Payment Received (no invoices.view)
    client.force_login(base_setup["sales_a"])
    assert client.get(reverse("billing:payments_received_list")).status_code == 403

    # CEO sees paid invoice only (not unpaid), plus CSV export works
    client.force_login(base_setup["ceo"])
    resp = client.get(reverse("billing:payments_received_list"))
    assert resp.status_code == 200
    rows = list(resp.context["page_obj"].object_list)
    assert paid in rows
    assert unpaid not in rows
    assert resp.context["total_received_inr"] == Decimal("10800.00")
    assert resp.context["total_tds_inr"] == Decimal("1000.00")

    csv_resp = client.get(reverse("billing:payments_received_list") + "?export=csv")
    assert csv_resp.status_code == 200
    assert b"INV/PAY/PAID" in csv_resp.content
    assert b"INV/PAY/UNPAID" not in csv_resp.content


def test_user_deactivate_and_delete(base_setup):
    client = DjangoClient()
    ceo = base_setup["ceo"]
    sales_a = base_setup["sales_a"]  # owns c_intra? Wait: sales_a owns created clients (ProtectedError)
    temp_user = User.objects.create_user(
        username="temp_helper", email="temp@example.com", password="StrongPass@2027", role=User.Role.SALES
    )

    # Non-CEO cannot deactivate or delete users
    client.force_login(base_setup["ca"])
    assert client.post(reverse("accounts:user_toggle_active", args=[temp_user.pk])).status_code == 403
    assert client.post(reverse("accounts:user_delete", args=[temp_user.pk])).status_code == 403

    client.force_login(ceo)
    # Cannot delete or deactivate self
    client.post(reverse("accounts:user_toggle_active", args=[ceo.pk]))
    client.post(reverse("accounts:user_delete", args=[ceo.pk]))
    ceo.refresh_from_db()
    assert ceo.is_active is True

    # Toggle deactivate & reactivate
    client.post(reverse("accounts:user_toggle_active", args=[temp_user.pk]))
    temp_user.refresh_from_db()
    assert temp_user.is_active is False
    client.post(reverse("accounts:user_toggle_active", args=[temp_user.pk]))
    temp_user.refresh_from_db()
    assert temp_user.is_active is True

    # Deleting user with NO linked records deletes permanently
    client.post(reverse("accounts:user_delete", args=[temp_user.pk]))
    assert not User.objects.filter(pk=temp_user.pk).exists()

    # Deleting user WITH linked records safely deactivates instead of crashing
    client.post(reverse("accounts:user_delete", args=[sales_a.pk]))
    sales_a.refresh_from_db()
    assert sales_a.is_active is False


def test_users_crud_ceo_only(base_setup):
    from apps.mcp_server.tools import call_tool_for_user

    target = User.objects.create_user(
        username="target_user", email="target@example.com", password="StrongPass@2027", role=User.Role.SALES
    )
    client = DjangoClient()

    # CA, Vendor Manager, and Sales are ALL blocked (403) on every user CRUD endpoint + MCP
    for role_key in ("ca", "vm", "sales_a"):
        u = base_setup[role_key]
        client.force_login(u)
        assert client.get(reverse("accounts:user_list")).status_code == 403
        assert client.get(reverse("accounts:user_create")).status_code == 403
        assert client.post(reverse("accounts:user_create"), {"username": "x"}).status_code == 403
        assert client.get(reverse("accounts:user_edit", args=[target.pk])).status_code == 403
        assert client.post(reverse("accounts:user_edit", args=[target.pk]), {}).status_code == 403
        assert client.post(reverse("accounts:user_toggle_active", args=[target.pk])).status_code == 403
        assert client.post(reverse("accounts:user_delete", args=[target.pk])).status_code == 403
        assert client.post(reverse("accounts:user_resend_invite", args=[target.pk])).status_code == 403
        try:
            call_tool_for_user(u, "list_users", {})
            raise AssertionError(f"{role_key} should not access list_users MCP tool")
        except PermissionError:
            pass

    # CEO has full access
    client.force_login(base_setup["ceo"])
    assert client.get(reverse("accounts:user_list")).status_code == 200
    assert client.get(reverse("accounts:user_create")).status_code == 200
    assert client.get(reverse("accounts:user_edit", args=[target.pk])).status_code == 200
    assert isinstance(call_tool_for_user(base_setup["ceo"], "list_users", {}), list)
