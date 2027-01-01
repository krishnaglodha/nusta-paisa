from datetime import date

from django.db import transaction

from apps.core.models import CompanySettings, DocumentSequence


def get_indian_fy(dt: date | None = None) -> str:
    """Return Indian Financial Year string (Apr–Mar), e.g. 2027-01-01 -> '2026-27'."""
    dt = dt or date.today()
    if dt.month >= 4:
        start_year = dt.year
    else:
        start_year = dt.year - 1
    end_short = str(start_year + 1)[-2:]
    return f"{start_year}-{end_short}"


def get_indian_fy_bounds(fy_str: str) -> tuple[date, date]:
    """Return (start_date, end_date) for an Indian FY string like '2026-27'."""
    start_year = int(fy_str.split("-")[0])
    return date(start_year, 4, 1), date(start_year + 1, 3, 31)


def get_quarter_bounds(fy_str: str, quarter: int) -> tuple[date, date]:
    start_year = int(fy_str.split("-")[0])
    if quarter == 1:
        return date(start_year, 4, 1), date(start_year, 6, 30)
    if quarter == 2:
        return date(start_year, 7, 1), date(start_year, 9, 30)
    if quarter == 3:
        return date(start_year, 10, 1), date(start_year, 12, 31)
    return date(start_year + 1, 1, 1), date(start_year + 1, 3, 31)


def next_document_number(doc_type: str, issue_date: date | None = None, prefix: str | None = None) -> str:
    issue_date = issue_date or date.today()
    fy = get_indian_fy(issue_date)
    if not prefix:
        cfg = CompanySettings.load()
        prefix_map = {
            DocumentSequence.DocType.QUOTATION: cfg.quotation_prefix,
            DocumentSequence.DocType.PROFORMA: cfg.proforma_prefix,
            DocumentSequence.DocType.INVOICE: cfg.invoice_prefix,
        }
        prefix = prefix_map.get(doc_type, doc_type)

    with transaction.atomic():
        seq, _ = DocumentSequence.objects.select_for_update().get_or_create(
            doc_type=doc_type,
            financial_year=fy,
            defaults={"last_number": 0},
        )
        seq.last_number += 1
        seq.save(update_fields=["last_number"])
        return f"{prefix}/{fy}/{seq.last_number:03d}"
