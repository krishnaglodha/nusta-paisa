import os
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import User
from apps.billing.models import (
    Invoice,
    InvoiceItem,
    InvoicePayment,
    ProformaInvoice,
    ProformaInvoiceItem,
    Quotation,
    QuotationItem,
    RecurringInvoiceSchedule,
)
from apps.billing.services.tax import apply_document_totals, determine_tax_type
from apps.checklist.services import sync_checklist_for_invoice, sync_checklist_for_vendor_payment
from apps.clients.models import Client
from apps.core.constants import DEFAULT_CURRENCIES
from apps.core.models import CompanyBankAccount, CompanySettings, Currency, DocumentSequence
from apps.core.services.numbering import next_document_number
from apps.vendors.models import Vendor, VendorPayment


class Command(BaseCommand):
    help = "Seed sample company, currencies, bank accounts, demo data, and optional role users."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            type=str,
            default=os.environ.get("SEED_DEMO_PASSWORD", ""),
            help="Password for newly created demo users (leave empty for unusable password / invite flow).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        seed_password = (options.get("password") or "").strip()
        # 1. Company settings
        company = CompanySettings.load()
        company.company_name = "Rotten Grapes Private Limited"
        company.legal_name = "Rotten Grapes Private Limited"
        company.email = "billing@nustapaisa.local"
        company.phone = "+91 20 4000 1234"
        company.address_line1 = "Baner IT Park, 4th Floor"
        company.city = "Pune"
        company.state_code = "27"
        company.pincode = "411045"
        company.gstin = "27AABCN1234F1Z5"
        company.pan = "AABCN1234F"
        company.lut_number = "AD2704260012345"
        company.lut_valid_until = date(2027, 3, 31)
        company.bank_name = "HDFC Bank Ltd."
        company.account_holder_name = "Rotten Grapes Private Limited"
        company.account_number = "50200012345678"
        company.ifsc_code = "HDFC0000123"
        company.branch = "Baner, Pune"
        company.swift_code = "HDFCINBB"
        company.upi_id = "nustapaisa@hdfcbank"
        company.primary_color = "#39C5C7"
        company.secondary_color = "#CBC42B"
        company.save()

        # 2. Sample Role Users (no hardcoded default password)
        users_spec = [
            ("ceo", "ceo@nustapaisa.local", User.Role.CEO, "Aarav", "Deshmukh", True),
            ("ca", "ca@nustapaisa.local", User.Role.CA, "Meera", "Kulkarni", False),
            ("vendor_mgr", "vendor@nustapaisa.local", User.Role.VENDOR_MANAGER, "Rohan", "Joshi", False),
            ("sales", "sales@nustapaisa.local", User.Role.SALES, "Priya", "Patil", False),
        ]
        created_users = {}
        for username, email, role, fname, lname, is_super in users_spec:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "email": email,
                    "role": role,
                    "first_name": fname,
                    "last_name": lname,
                    "is_staff": is_super,
                    "is_superuser": is_super,
                },
            )
            if created:
                if seed_password:
                    user.set_password(seed_password)
                else:
                    user.set_unusable_password()
                user.save()
                self.stdout.write(self.style.SUCCESS(f"Created user '{username}' ({role})"))
            created_users[role] = user

        ceo = created_users[User.Role.CEO]
        sales = created_users[User.Role.SALES]
        vm = created_users[User.Role.VENDOR_MANAGER]

        # 3. Currencies
        cur_map = {}
        for code, name, symbol, is_base, fallback in DEFAULT_CURRENCIES:
            cur, _ = Currency.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "symbol": symbol,
                    "is_base": is_base,
                    "fallback_rate_to_inr": Decimal(fallback),
                    "is_active": True,
                },
            )
            cur_map[code] = cur

        # 3b. Seed initial company bank accounts if none exist yet
        if not company.bank_accounts.exists():
            CompanyBankAccount.objects.create(
                company=company,
                label="HDFC Current (INR)",
                bank_name=company.bank_name or "HDFC Bank Ltd.",
                account_holder_name=company.account_holder_name or company.company_name,
                account_number=company.account_number or "50200012345678",
                ifsc_code=company.ifsc_code or "HDFC0000123",
                branch=company.branch or "Baner, Pune",
                swift_code=company.swift_code or "HDFCINBB",
                upi_id=company.upi_id or "nustapaisa@hdfcbank",
                currency=cur_map["INR"],
                is_default=True,
                is_active=True,
            )
            CompanyBankAccount.objects.create(
                company=company,
                label="ICICI EEFC (USD Wire)",
                bank_name="ICICI Bank Ltd.",
                account_holder_name=company.company_name,
                account_number="000405098765",
                ifsc_code="ICIC0000004",
                branch="FC Road, Pune",
                swift_code="ICICINBBCTS",
                currency=cur_map["USD"],
                is_default=False,
                is_active=True,
            )

        # Skip sample transactions if already seeded
        if Client.objects.exists():
            self.stdout.write(self.style.WARNING("Sample data already exists — initial logins ensured."))
            return

        # 4. Clients (intra-state, inter-state, US export LUT)
        c_pune = Client.objects.create(
            name="Sahyadri Tech Labs",
            company_name="Sahyadri Tech Labs Pvt. Ltd.",
            email="ap@sahyadritech.in",
            contact_person="Vikram Rao",
            city="Pune",
            state_code="27",
            pincode="411004",
            country="India",
            currency=cur_map["INR"],
            gst_treatment=Client.GSTTreatment.REGISTERED_REGULAR,
            gstin="27AAECS4567D1Z2",
            pan="AAECS4567D",
            default_tds_rate=Decimal("10.00"),
            created_by=ceo,
        )
        c_blr = Client.objects.create(
            name="Indus Cloud Systems",
            company_name="Indus Cloud Systems LLP",
            email="finance@induscloud.in",
            contact_person="Ananya Nair",
            city="Bengaluru",
            state_code="29",
            pincode="560001",
            country="India",
            currency=cur_map["INR"],
            gst_treatment=Client.GSTTreatment.REGISTERED_REGULAR,
            gstin="29AABFI9876K1Z9",
            pan="AABFI9876K",
            default_tds_rate=Decimal("10.00"),
            created_by=sales,
        )
        c_us = Client.objects.create(
            name="NorthStar SaaS Inc.",
            company_name="NorthStar SaaS Inc.",
            email="billing@northstarsaas.com",
            contact_person="Daniel Carter",
            city="Austin",
            state_code="",
            country="United States",
            currency=cur_map["USD"],
            gst_treatment=Client.GSTTreatment.EXPORT_LUT,
            default_tds_rate=Decimal("0.00"),
            created_by=ceo,
        )

        today = date.today()

        # 5. Sample Quotation (owned by Sales)
        qt = Quotation.objects.create(
            number=next_document_number(DocumentSequence.DocType.QUOTATION, today),
            client=c_blr,
            currency=c_blr.currency,
            exchange_rate_to_inr=Decimal("1.000000"),
            issue_date=today - timedelta(days=10),
            valid_until=today + timedelta(days=20),
            tax_type=determine_tax_type(company.state_code, c_blr),
            place_of_supply="29 - Karnataka",
            status=Quotation.Status.SENT,
            created_by=sales,
        )
        QuotationItem.objects.create(
            quotation=qt,
            description="Custom Analytics Dashboard Development",
            hsn_sac="998314",
            quantity=Decimal("1"),
            unit="Project",
            unit_price=Decimal("250000.00"),
            gst_rate=Decimal("18.00"),
        )
        apply_document_totals(qt, qt.items.all())
        qt.save()

        # 6. Sample Proforma Invoice (owned by Sales)
        pi = ProformaInvoice.objects.create(
            number=next_document_number(DocumentSequence.DocType.PROFORMA, today),
            client=c_blr,
            currency=c_blr.currency,
            exchange_rate_to_inr=Decimal("1.000000"),
            issue_date=today - timedelta(days=5),
            due_date=today + timedelta(days=25),
            tax_type=determine_tax_type(company.state_code, c_blr),
            place_of_supply="29 - Karnataka",
            status=ProformaInvoice.Status.SENT,
            created_by=sales,
        )
        ProformaInvoiceItem.objects.create(
            proforma=pi,
            description="Phase 1 Milestone — API & Backend Architecture",
            hsn_sac="998314",
            quantity=Decimal("1"),
            unit="Milestone",
            unit_price=Decimal("120000.00"),
            gst_rate=Decimal("18.00"),
        )
        apply_document_totals(pi, pi.items.all())
        pi.save()

        # 7. Sample Intra-state Invoice (Paid with TDS)
        inv1 = Invoice.objects.create(
            number=next_document_number(DocumentSequence.DocType.INVOICE, today - timedelta(days=35)),
            client=c_pune,
            currency=c_pune.currency,
            exchange_rate_to_inr=Decimal("1.000000"),
            issue_date=today - timedelta(days=35),
            due_date=today - timedelta(days=5),
            tax_type=determine_tax_type(company.state_code, c_pune),
            place_of_supply="27 - Maharashtra",
            tds_rate=Decimal("10.00"),
            status=Invoice.Status.SENT,
            created_by=ceo,
        )
        InvoiceItem.objects.create(
            invoice=inv1,
            description="Monthly DevOps & Cloud Retainer",
            hsn_sac="998316",
            quantity=Decimal("1"),
            unit="Month",
            unit_price=Decimal("100000.00"),
            gst_rate=Decimal("18.00"),
        )
        apply_document_totals(inv1, inv1.items.all())
        inv1.save()
        InvoicePayment.objects.create(
            invoice=inv1,
            payment_date=today - timedelta(days=7),
            amount_received=Decimal("108000.00"),
            tds_deducted=Decimal("10000.00"),
            payment_mode=InvoicePayment.PaymentMode.NEFT,
            reference_number="NEFT202612250091",
            recorded_by=ceo,
        )
        sync_checklist_for_invoice(inv1)

        # 8. Sample USD Export LUT Invoice (Recurring Monthly!)
        inv2 = Invoice.objects.create(
            number=next_document_number(DocumentSequence.DocType.INVOICE, today - timedelta(days=3)),
            client=c_us,
            currency=c_us.currency,
            exchange_rate_to_inr=Decimal("84.000000"),
            issue_date=today - timedelta(days=3),
            due_date=today + timedelta(days=27),
            tax_type=determine_tax_type(company.state_code, c_us),
            place_of_supply="Export (LUT)",
            lut_number_snapshot=company.lut_number,
            tds_rate=Decimal("0.00"),
            status=Invoice.Status.SENT,
            created_by=ceo,
        )
        InvoiceItem.objects.create(
            invoice=inv2,
            description="Dedicated Full-Stack Engineering Retainer",
            hsn_sac="998314",
            quantity=Decimal("1"),
            unit="Month",
            unit_price=Decimal("4500.00"),
            gst_rate=Decimal("0.00"),
        )
        apply_document_totals(inv2, inv2.items.all())
        inv2.save()
        sync_checklist_for_invoice(inv2)

        RecurringInvoiceSchedule.objects.create(
            template_invoice=inv2,
            frequency=RecurringInvoiceSchedule.Frequency.MONTHLY,
            anchor_day=1,
            next_run_date=(today.replace(day=1) + timedelta(days=32)).replace(day=1),
            delivery_mode=RecurringInvoiceSchedule.DeliveryMode.SEND_EMAIL,
            refresh_fx_rate=True,
            payment_terms_days=30,
            status=RecurringInvoiceSchedule.Status.ACTIVE,
            created_by=ceo,
        )

        # 9. Vendors & Vendor Payment
        v_cloud = Vendor.objects.create(
            name="AWS India",
            company_name="Amazon Web Services India Pvt. Ltd.",
            email="billing@aws.local",
            state_code="27",
            gstin="27AABCA1234E1Z1",
            category=Vendor.Category.CLOUD_SAAS,
            default_tds_section="194C",
            default_tds_rate=Decimal("2.00"),
            created_by=vm,
        )
        vp1 = VendorPayment.objects.create(
            vendor=v_cloud,
            bill_number="AWS-IN-2026-1201",
            bill_date=today - timedelta(days=12),
            payment_date=today - timedelta(days=10),
            currency=cur_map["INR"],
            exchange_rate_to_inr=Decimal("1.000000"),
            taxable_amount=Decimal("45000.00"),
            cgst_amount=Decimal("4050.00"),
            sgst_amount=Decimal("4050.00"),
            igst_amount=Decimal("0.00"),
            tds_section="194C",
            tds_rate=Decimal("2.00"),
            status=VendorPayment.Status.PAID,
            payment_mode=VendorPayment.PaymentMode.NEFT,
            reference_number="HDFCN20261221001",
            created_by=vm,
        )
        sync_checklist_for_vendor_payment(vp1)

        # 10. Sample Finance Document record notice
        self.stdout.write(
            self.style.SUCCESS(
                "Seed complete! Use `createsuperuser`, `--password <pw>`, or password-invite links to enable login."
            )
        )
