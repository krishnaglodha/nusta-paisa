import csv
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.clients.models import GSTIN_RE, Client
from apps.core.constants import INDIAN_STATE_MAP
from apps.core.models import CompanyBankAccount, Currency

COUNTRY_NAMES = {
    "IN": "India",
    "US": "United States",
    "AE": "United Arab Emirates",
    "TH": "Thailand",
    "JP": "Japan",
    "KR": "South Korea",
    "CA": "Canada",
    "AU": "Australia",
    "ZA": "South Africa",
    "SG": "Singapore",
    "DZ": "Algeria",
    "BD": "Bangladesh",
    "NL": "Netherlands",
    "NZ": "New Zealand",
    "SA": "Saudi Arabia",
    "DE": "Germany",
    "IE": "Ireland",
    "IT": "Italy",
    "GN": "Guinea",
    "GB": "United Kingdom",
    "OM": "Oman",
}

COUNTRY_DEFAULT_CURRENCY = {
    "IN": "INR",
    "AE": "AED",
    "AU": "AUD",
    "CA": "CAD",
    "SG": "SGD",
    "GB": "GBP",
    "DE": "EUR",
    "NL": "EUR",
    "IT": "EUR",
    "IE": "EUR",
}

SELF_NAMES = {"rotten grapes pvt. ltd.", "rotten grapes private limited"}


def _clean(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", val.replace("\xa0", " ").replace("\t", " ")).strip()


def _clean_phone(val: str | None) -> str:
    s = _clean(val)
    return "" if s in ("", "-") else s[:40]


class Command(BaseCommand):
    help = "Import clients from a Refrens-style Clients.csv file idempotently."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default="Clients.csv")
        parser.add_argument("--owner", default="ceo", help="Username to set as created_by")
        parser.add_argument("--include-prospects", action="store_true", help="Also import Prospect rows")

    @transaction.atomic
    def handle(self, *args, **options):
        path = Path(options["csv_path"])
        if not path.exists():
            raise CommandError(f"CSV file not found: {path}")

        owner = (
            User.objects.filter(username=options["owner"]).first() or User.objects.filter(is_superuser=True).first()
        )
        if not owner:
            raise CommandError("No owner user found. Run seed_demo or create a superuser first.")

        currencies = {c.code.upper(): c for c in Currency.objects.all()}
        inr_bank = (
            CompanyBankAccount.objects.filter(is_active=True, currency__code="INR").first()
            or CompanyBankAccount.objects.filter(is_active=True, is_default=True).first()
        )
        usd_bank = CompanyBankAccount.objects.filter(is_active=True, currency__code="USD").first() or inr_bank

        created = 0
        updated = 0
        skipped = []
        missing_email = []

        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for idx, row in enumerate(reader, start=2):
                name = _clean(row.get("Name"))
                if not name:
                    skipped.append((idx, "<empty name>"))
                    continue
                if name.lower() in SELF_NAMES:
                    skipped.append((idx, f"{name} (own company)"))
                    continue
                kind = _clean(row.get("Select Clients/Prospects"))
                if kind.lower() == "prospect" and not options["include_prospects"]:
                    skipped.append((idx, f"{name} (prospect)"))
                    continue

                country_code = _clean(row.get("Country")).upper() or "IN"
                country_name = COUNTRY_NAMES.get(country_code, country_code)
                is_india = country_code == "IN"

                raw_cur = _clean(row.get("Client Currency")).upper()
                cur_code = raw_cur if raw_cur in currencies else COUNTRY_DEFAULT_CURRENCY.get(country_code, "USD")
                currency = currencies.get(cur_code) or currencies["INR"]

                gstin = _clean(row.get("GSTIN")).upper()
                if not GSTIN_RE.match(gstin):
                    gstin = ""
                pan = _clean(row.get("Pan")).upper()[:10]

                tax_type_raw = _clean(row.get("Client Tax Type")).lower()
                if "special economic zone" in tax_type_raw or "sez" in tax_type_raw:
                    gst_treatment = Client.GSTTreatment.SEZ
                elif tax_type_raw == "exp" or not is_india:
                    gst_treatment = Client.GSTTreatment.EXPORT_LUT
                elif gstin:
                    gst_treatment = Client.GSTTreatment.REGISTERED_REGULAR
                else:
                    gst_treatment = Client.GSTTreatment.UNREGISTERED

                raw_state = _clean(row.get("GST State Code")).zfill(2) if _clean(row.get("GST State Code")) else ""
                state_code = raw_state if (is_india and raw_state in INDIAN_STATE_MAP) else ""

                email = _clean(row.get("Email"))
                if not email:
                    missing_email.append(name)

                status_raw = _clean(row.get("Status")).lower()
                is_active = status_raw != "churned"

                notes_parts = []
                for label, col in [
                    ("Industry", "Industry"),
                    ("CIN", "CIN"),
                    ("Tax ID", "Tax Id"),
                    ("Status", "Status"),
                    ("Created On", "Created On"),
                    ("Refrens Key", "Unique Key"),
                ]:
                    val = _clean(row.get(col))
                    if val and val != "-":
                        notes_parts.append(f"{label}: {val}")
                if not email:
                    notes_parts.append("Email missing in Clients.csv")

                bank = inr_bank if currency.code == "INR" else usd_bank

                defaults = {
                    "company_name": name,
                    "email": email,
                    "phone": _clean_phone(row.get("Phone")),
                    "address_line1": _clean(row.get("Street"))[:255],
                    "city": _clean(row.get("City"))[:100],
                    "state_code": state_code,
                    "pincode": _clean(row.get("Postal Code"))[:16],
                    "country": country_name,
                    "currency": currency,
                    "default_bank_account": bank,
                    "gst_treatment": gst_treatment,
                    "gstin": gstin,
                    "pan": pan,
                    "is_active": is_active,
                    "notes": " | ".join(notes_parts),
                    "created_by": owner,
                }

                existing = Client.objects.filter(name__iexact=name).first()
                if existing:
                    for k, v in defaults.items():
                        if k == "created_by":
                            continue
                        setattr(existing, k, v)
                    existing.save()
                    updated += 1
                else:
                    Client.objects.create(name=name, **defaults)
                    created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Import finished: created={created}, updated={updated}, skipped={len(skipped)}, missing_email={len(missing_email)}"
            )
        )
        if skipped:
            self.stdout.write(f"Skipped: {skipped}")
        if missing_email:
            self.stdout.write(f"Missing email ({len(missing_email)}): {missing_email}")
