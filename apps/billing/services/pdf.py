from django.conf import settings
from django.template.loader import render_to_string
from weasyprint import HTML

from apps.core.models import CompanySettings
from apps.core.services.formatting import number_to_words


def render_document_pdf(doc, doc_kind: str) -> bytes:
    """
    doc_kind: 'quotation' | 'proforma' | 'invoice'
    Returns raw PDF bytes rendered via WeasyPrint.
    """
    company = CompanySettings.load()
    logo_url = None
    if company.logo and hasattr(company.logo, "path"):
        try:
            logo_url = f"file://{company.logo.path}"
        except Exception:
            logo_url = None
    if not logo_url:
        fallback_logo = settings.BASE_DIR / "static" / "image" / "rottengrapes_logo.png"
        if fallback_logo.exists():
            logo_url = f"file://{fallback_logo}"

    signature_url = None
    if company.signature and hasattr(company.signature, "path"):
        try:
            signature_url = f"file://{company.signature.path}"
        except Exception:
            signature_url = None

    title_map = {
        "quotation": "QUOTATION",
        "proforma": "PROFORMA INVOICE",
        "invoice": "TAX INVOICE",
    }
    selected_bank = (
        getattr(doc, "bank_account", None)
        or getattr(doc.client, "default_bank_account", None)
        or company.default_bank_account
    )
    html_str = render_to_string(
        "billing/pdf/document.html",
        {
            "doc": doc,
            "doc_kind": doc_kind,
            "doc_title": title_map.get(doc_kind, "DOCUMENT"),
            "company": company,
            "bank": selected_bank,
            "logo_url": logo_url,
            "signature_url": signature_url,
            "amount_in_words": number_to_words(doc.grand_total, doc.currency.code),
            "items": doc.items.all(),
        },
    )
    return HTML(string=html_str, base_url="/").write_pdf()
