import csv
import json
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Max, Q, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.permissions import has_permission, permission_required, scope_queryset
from apps.billing.forms import (
    InvoiceForm,
    InvoiceItemFormSet,
    InvoicePaymentForm,
    ProformaInvoiceForm,
    ProformaItemFormSet,
    QuotationForm,
    QuotationItemFormSet,
    RecurringScheduleUpdateForm,
    SendEmailForm,
)
from apps.billing.models import (
    Invoice,
    ProformaInvoice,
    Quotation,
    RecurringInvoiceSchedule,
    TaxType,
)
from apps.billing.services.conversion import (
    convert_proforma_to_invoice,
    convert_quotation_to_invoice,
    convert_quotation_to_proforma,
)
from apps.billing.services.pdf import render_document_pdf
from apps.billing.services.recurring import generate_recurring_invoice
from apps.billing.services.tax import apply_document_totals, determine_tax_type
from apps.checklist.services import sync_checklist_for_invoice, sync_checklist_for_invoice_payment
from apps.clients.models import Client
from apps.core.models import CompanySettings, Currency, DocumentSequence
from apps.core.services.exchange_rate import get_latest_rate_to_inr
from apps.core.services.numbering import next_document_number


def _client_meta_json(client_qs):
    data = {}
    company = CompanySettings.load()
    for c in client_qs.select_related("currency"):
        data[str(c.pk)] = {
            "currency_id": c.currency_id,
            "currency_code": c.currency.code,
            "currency_symbol": c.currency.symbol,
            "bank_account_id": c.default_bank_account_id or "",
            "fx_rate": str(c.currency.latest_rate_to_inr),
            "tax_type": determine_tax_type(company.state_code, c),
            "place_of_supply": c.place_of_supply_label,
            "default_tds_rate": str(c.default_tds_rate),
            "gst_treatment": c.gst_treatment,
        }
    return json.dumps(data)


def _currency_meta_json():
    return json.dumps(
        {
            str(c.pk): {"code": c.code, "symbol": c.symbol, "fx_rate": str(c.latest_rate_to_inr)}
            for c in Currency.objects.filter(is_active=True)
        }
    )


def _get_scoped(user, model, pk):
    obj = scope_queryset(user, model.objects.select_related("client", "currency", "created_by")).filter(pk=pk).first()
    if not obj:
        raise Http404("Document not found or access denied.")
    return obj


# --- JSON helper for dynamic client/FX selection ---
@login_required
def client_tax_meta_view(request, client_id):
    client = scope_queryset(request.user, Client.objects.select_related("currency")).filter(pk=client_id).first()
    if not client:
        return JsonResponse({"error": "Not found"}, status=404)
    company = CompanySettings.load()
    return JsonResponse(
        {
            "currency_id": client.currency_id,
            "currency_code": client.currency.code,
            "currency_symbol": client.currency.symbol,
            "bank_account_id": client.default_bank_account_id or "",
            "fx_rate": str(get_latest_rate_to_inr(client.currency.code)),
            "tax_type": determine_tax_type(company.state_code, client),
            "place_of_supply": client.place_of_supply_label,
            "default_tds_rate": str(client.default_tds_rate),
        }
    )


def _apply_doc_filters(request, qs):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    client_id = request.GET.get("client", "").strip()
    currency_id = request.GET.get("currency", "").strip()
    tax_type = request.GET.get("tax_type", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    if q:
        qs = qs.filter(
            Q(number__icontains=q)
            | Q(client__name__icontains=q)
            | Q(client__company_name__icontains=q)
            | Q(notes__icontains=q)
        )
    if status:
        qs = qs.filter(status=status)
    if client_id.isdigit():
        qs = qs.filter(client_id=int(client_id))
    if currency_id.isdigit():
        qs = qs.filter(currency_id=int(currency_id))
    if tax_type:
        qs = qs.filter(tax_type=tax_type)
    if date_from:
        qs = qs.filter(issue_date__gte=date_from)
    if date_to:
        qs = qs.filter(issue_date__lte=date_to)

    filters = {
        "q": q,
        "status": status,
        "client": client_id,
        "currency": currency_id,
        "tax_type": tax_type,
        "date_from": date_from,
        "date_to": date_to,
    }
    return qs, filters


def _filter_querystring(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


# ===================== QUOTATIONS =====================
@permission_required("quotations.view")
def quotation_list_view(request):
    base_qs = scope_queryset(request.user, Quotation.objects.select_related("client", "currency", "created_by"))
    open_count = base_qs.exclude(status=Quotation.Status.CONVERTED).count()
    converted_count = base_qs.filter(status=Quotation.Status.CONVERTED).count()
    qs, filters = _apply_doc_filters(request, base_qs)
    if not filters["status"]:
        qs = qs.exclude(status=Quotation.Status.CONVERTED)
    clients_qs = scope_queryset(request.user, Client.objects.all()).order_by("name")
    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "billing/doc_list.html",
        {
            "page_obj": page_obj,
            "doc_kind": "quotation",
            "title": "Quotations",
            "create_url_name": "billing:quotation_create",
            "detail_url_name": "billing:quotation_detail",
            "delete_url_name": "billing:quotation_delete",
            "list_url_name": "billing:quotation_list",
            "can_write": has_permission(request.user, "quotations.write"),
            "can_send": has_permission(request.user, "quotations.send"),
            "bulk_url_name": "billing:quotation_bulk_action",
            "statuses": Quotation.Status.choices,
            "clients": clients_qs,
            "currencies": Currency.objects.filter(is_active=True),
            "tax_types": TaxType.choices,
            "filters": filters,
            "filter_qs": _filter_querystring(request),
            "total_count": qs.count(),
            "open_count": open_count,
            "converted_count": converted_count,
        },
    )


@permission_required("quotations.write")
def quotation_form_view(request, pk=None):
    company = CompanySettings.load()
    instance = _get_scoped(request.user, Quotation, pk) if pk else None
    client_qs = scope_queryset(request.user, Client.objects.filter(is_active=True))
    form = QuotationForm(request.POST or None, instance=instance, client_qs=client_qs)
    formset = QuotationItemFormSet(request.POST or None, instance=instance, prefix="items")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            doc = form.save(commit=False)
            if not doc.pk:
                doc.number = next_document_number(DocumentSequence.DocType.QUOTATION, doc.issue_date)
                doc.created_by = request.user
            doc.tax_type = determine_tax_type(company.state_code, doc.client)
            doc.place_of_supply = doc.client.place_of_supply_label
            if not doc.bank_account_id and doc.client.default_bank_account_id:
                doc.bank_account_id = doc.client.default_bank_account_id
            doc.save()
            formset.instance = doc
            formset.save()
            apply_document_totals(doc, doc.items.all())
            doc.save()
        messages.success(request, f"Quotation {doc.number} saved.")
        return redirect("billing:quotation_detail", pk=doc.pk)
    return render(
        request,
        "billing/doc_form.html",
        {
            "form": form,
            "formset": formset,
            "doc": instance,
            "doc_kind": "quotation",
            "title": f"Edit {instance.number}" if instance else "New Quotation",
            "list_url_name": "billing:quotation_list",
            "client_meta_json": _client_meta_json(client_qs),
            "currency_meta_json": _currency_meta_json(),
            "company": company,
        },
    )


@permission_required("quotations.view")
def quotation_detail_view(request, pk):
    doc = _get_scoped(request.user, Quotation, pk)
    company = CompanySettings.load()
    email_form = SendEmailForm(
        initial={
            "to_email": doc.client.email,
            "cc_emails": doc.client.cc_emails,
            "subject": f"Quotation {doc.number} from {company.company_name}",
            "body": f"Dear {doc.client.contact_person or doc.client.name},\n\nPlease find attached Quotation {doc.number} valid until {doc.valid_until:%d %b %Y}.\n\nBest regards,\n{company.company_name}",
        }
    )
    return render(
        request,
        "billing/doc_detail.html",
        {
            "doc": doc,
            "doc_kind": "quotation",
            "doc_title": "Quotation",
            "edit_url_name": "billing:quotation_edit",
            "pdf_url_name": "billing:quotation_pdf",
            "send_url_name": "billing:quotation_send",
            "delete_url_name": "billing:quotation_delete",
            "can_write": has_permission(request.user, "quotations.write"),
            "can_send": has_permission(request.user, "quotations.send"),
            "can_convert_pi": has_permission(request.user, "quotations.convert_proforma")
            and doc.status != Quotation.Status.CONVERTED,
            "can_convert_inv": has_permission(request.user, "quotations.convert_invoice")
            and doc.status != Quotation.Status.CONVERTED,
            "linked_proforma": doc.proforma_invoices.order_by("-id").first(),
            "linked_invoice": doc.invoices.order_by("-issue_date").first(),
            "email_form": email_form,
            "company": company,
        },
    )


@permission_required("quotations.view")
def quotation_pdf_view(request, pk):
    doc = _get_scoped(request.user, Quotation, pk)
    pdf_bytes = render_document_pdf(doc, "quotation")
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{doc.number.replace("/", "_")}.pdf"'
    return resp


@permission_required("quotations.send")
def quotation_send_view(request, pk):
    doc = _get_scoped(request.user, Quotation, pk)
    if request.method == "POST":
        form = SendEmailForm(request.POST)
        if form.is_valid():
            from apps.notifications.tasks import send_document_email_task

            send_document_email_task.delay(
                doc_type="QUOTATION",
                doc_id=doc.pk,
                to_email=form.cleaned_data["to_email"],
                cc_emails=form.cleaned_data["cc_emails"],
                subject=form.cleaned_data["subject"],
                body=form.cleaned_data["body"],
                sent_by_id=request.user.pk,
            )
            doc.status = Quotation.Status.SENT
            doc.sent_at = timezone.now()
            doc.save(update_fields=["status", "sent_at", "updated_at"])
            messages.success(request, f"Quotation {doc.number} queued for email delivery.")
    return redirect("billing:quotation_detail", pk=doc.pk)


@permission_required("quotations.write")
def quotation_delete_view(request, pk):
    doc = _get_scoped(request.user, Quotation, pk)
    if request.method == "POST":
        num = doc.number
        doc.delete()
        messages.success(request, f"Quotation {num} deleted.")
        return redirect("billing:quotation_list")
    return redirect("billing:quotation_detail", pk=doc.pk)


@permission_required("quotations.convert_proforma")
def quotation_to_proforma_view(request, pk):
    doc = _get_scoped(request.user, Quotation, pk)
    if request.method == "POST":
        if doc.status == Quotation.Status.CONVERTED:
            messages.warning(request, f"{doc.number} has already been converted.")
            return redirect("billing:quotation_detail", pk=doc.pk)
        pi = convert_quotation_to_proforma(doc, request.user)
        messages.success(request, f"Converted {doc.number} → Proforma Invoice {pi.number}.")
        return redirect("billing:proforma_detail", pk=pi.pk)
    return redirect("billing:quotation_detail", pk=doc.pk)


@permission_required("quotations.convert_invoice")
def quotation_to_invoice_view(request, pk):
    doc = get_object_or_404(Quotation, pk=pk)
    if request.method == "POST":
        if doc.status == Quotation.Status.CONVERTED:
            messages.warning(request, f"{doc.number} has already been converted.")
            return redirect("billing:quotation_detail", pk=doc.pk)
        inv = convert_quotation_to_invoice(doc, request.user)
        messages.success(request, f"Converted {doc.number} → Tax Invoice {inv.number}.")
        return redirect("billing:invoice_detail", pk=inv.pk)
    return redirect("billing:quotation_detail", pk=doc.pk)


# ===================== PROFORMA INVOICES =====================
@permission_required("proformas.view")
def proforma_list_view(request):
    base_qs = scope_queryset(request.user, ProformaInvoice.objects.select_related("client", "currency", "created_by"))
    open_count = base_qs.exclude(status=ProformaInvoice.Status.CONVERTED).count()
    converted_count = base_qs.filter(status=ProformaInvoice.Status.CONVERTED).count()
    qs, filters = _apply_doc_filters(request, base_qs)
    if not filters["status"]:
        qs = qs.exclude(status=ProformaInvoice.Status.CONVERTED)
    clients_qs = scope_queryset(request.user, Client.objects.all()).order_by("name")
    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "billing/doc_list.html",
        {
            "page_obj": page_obj,
            "doc_kind": "proforma",
            "title": "Proforma Invoices",
            "create_url_name": "billing:proforma_create",
            "detail_url_name": "billing:proforma_detail",
            "delete_url_name": "billing:proforma_delete",
            "list_url_name": "billing:proforma_list",
            "can_write": has_permission(request.user, "proformas.write"),
            "can_send": has_permission(request.user, "proformas.send"),
            "bulk_url_name": "billing:proforma_bulk_action",
            "statuses": ProformaInvoice.Status.choices,
            "clients": clients_qs,
            "currencies": Currency.objects.filter(is_active=True),
            "tax_types": TaxType.choices,
            "filters": filters,
            "filter_qs": _filter_querystring(request),
            "total_count": qs.count(),
            "open_count": open_count,
            "converted_count": converted_count,
        },
    )


@permission_required("proformas.write")
def proforma_form_view(request, pk=None):
    company = CompanySettings.load()
    instance = _get_scoped(request.user, ProformaInvoice, pk) if pk else None
    client_qs = scope_queryset(request.user, Client.objects.filter(is_active=True))
    form = ProformaInvoiceForm(request.POST or None, instance=instance, client_qs=client_qs)
    formset = ProformaItemFormSet(request.POST or None, instance=instance, prefix="items")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            doc = form.save(commit=False)
            if not doc.pk:
                doc.number = next_document_number(DocumentSequence.DocType.PROFORMA, doc.issue_date)
                doc.created_by = request.user
            doc.tax_type = determine_tax_type(company.state_code, doc.client)
            doc.place_of_supply = doc.client.place_of_supply_label
            if not doc.bank_account_id and doc.client.default_bank_account_id:
                doc.bank_account_id = doc.client.default_bank_account_id
            doc.save()
            formset.instance = doc
            formset.save()
            apply_document_totals(doc, doc.items.all())
            doc.save()
        messages.success(request, f"Proforma Invoice {doc.number} saved.")
        return redirect("billing:proforma_detail", pk=doc.pk)
    return render(
        request,
        "billing/doc_form.html",
        {
            "form": form,
            "formset": formset,
            "doc": instance,
            "doc_kind": "proforma",
            "title": f"Edit {instance.number}" if instance else "New Proforma Invoice",
            "list_url_name": "billing:proforma_list",
            "client_meta_json": _client_meta_json(client_qs),
            "currency_meta_json": _currency_meta_json(),
            "company": company,
        },
    )


@permission_required("proformas.view")
def proforma_detail_view(request, pk):
    doc = _get_scoped(request.user, ProformaInvoice, pk)
    company = CompanySettings.load()
    email_form = SendEmailForm(
        initial={
            "to_email": doc.client.email,
            "cc_emails": doc.client.cc_emails,
            "subject": f"Proforma Invoice {doc.number} from {company.company_name}",
            "body": f"Dear {doc.client.contact_person or doc.client.name},\n\nPlease find attached Proforma Invoice {doc.number} due on {doc.due_date:%d %b %Y}.\n\nBest regards,\n{company.company_name}",
        }
    )
    return render(
        request,
        "billing/doc_detail.html",
        {
            "doc": doc,
            "doc_kind": "proforma",
            "doc_title": "Proforma Invoice",
            "edit_url_name": "billing:proforma_edit",
            "pdf_url_name": "billing:proforma_pdf",
            "send_url_name": "billing:proforma_send",
            "delete_url_name": "billing:proforma_delete",
            "can_write": has_permission(request.user, "proformas.write"),
            "can_send": has_permission(request.user, "proformas.send"),
            "can_convert_inv": has_permission(request.user, "proformas.convert_invoice")
            and doc.status != ProformaInvoice.Status.CONVERTED,
            "linked_invoice": doc.invoices.order_by("-issue_date").first(),
            "email_form": email_form,
            "company": company,
        },
    )


@permission_required("proformas.view")
def proforma_pdf_view(request, pk):
    doc = _get_scoped(request.user, ProformaInvoice, pk)
    pdf_bytes = render_document_pdf(doc, "proforma")
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{doc.number.replace("/", "_")}.pdf"'
    return resp


@permission_required("proformas.send")
def proforma_send_view(request, pk):
    doc = _get_scoped(request.user, ProformaInvoice, pk)
    if request.method == "POST":
        form = SendEmailForm(request.POST)
        if form.is_valid():
            from apps.notifications.tasks import send_document_email_task

            send_document_email_task.delay(
                doc_type="PROFORMA",
                doc_id=doc.pk,
                to_email=form.cleaned_data["to_email"],
                cc_emails=form.cleaned_data["cc_emails"],
                subject=form.cleaned_data["subject"],
                body=form.cleaned_data["body"],
                sent_by_id=request.user.pk,
            )
            doc.status = ProformaInvoice.Status.SENT
            doc.sent_at = timezone.now()
            doc.save(update_fields=["status", "sent_at", "updated_at"])
            messages.success(request, f"Proforma Invoice {doc.number} queued for email delivery.")
    return redirect("billing:proforma_detail", pk=doc.pk)


@permission_required("proformas.write")
def proforma_delete_view(request, pk):
    doc = _get_scoped(request.user, ProformaInvoice, pk)
    if request.method == "POST":
        num = doc.number
        doc.delete()
        messages.success(request, f"Proforma Invoice {num} deleted.")
        return redirect("billing:proforma_list")
    return redirect("billing:proforma_detail", pk=doc.pk)


@permission_required("proformas.convert_invoice")
def proforma_to_invoice_view(request, pk):
    doc = get_object_or_404(ProformaInvoice, pk=pk)
    if request.method == "POST":
        if doc.status == ProformaInvoice.Status.CONVERTED:
            messages.warning(request, f"{doc.number} has already been converted.")
            return redirect("billing:proforma_detail", pk=doc.pk)
        inv = convert_proforma_to_invoice(doc, request.user)
        messages.success(request, f"Converted {doc.number} → Tax Invoice {inv.number}.")
        return redirect("billing:invoice_detail", pk=inv.pk)
    return redirect("billing:proforma_detail", pk=doc.pk)


# ===================== TAX INVOICES =====================
@permission_required("invoices.view")
def invoice_list_view(request):
    qs = Invoice.objects.select_related("client", "currency", "created_by", "parent_recurring_schedule")
    qs, filters = _apply_doc_filters(request, qs)
    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "billing/doc_list.html",
        {
            "page_obj": page_obj,
            "doc_kind": "invoice",
            "title": "Tax Invoices",
            "create_url_name": "billing:invoice_create",
            "detail_url_name": "billing:invoice_detail",
            "delete_url_name": "billing:invoice_delete",
            "list_url_name": "billing:invoice_list",
            "can_write": has_permission(request.user, "invoices.write"),
            "can_send": has_permission(request.user, "invoices.send"),
            "bulk_url_name": "billing:invoice_bulk_action",
            "statuses": Invoice.Status.choices,
            "clients": Client.objects.all().order_by("name"),
            "currencies": Currency.objects.filter(is_active=True),
            "tax_types": TaxType.choices,
            "filters": filters,
            "filter_qs": _filter_querystring(request),
            "total_count": qs.count(),
        },
    )


@permission_required("invoices.write")
def invoice_form_view(request, pk=None):
    company = CompanySettings.load()
    instance = get_object_or_404(Invoice, pk=pk) if pk else None
    client_qs = Client.objects.filter(is_active=True)
    form = InvoiceForm(request.POST or None, instance=instance)
    formset = InvoiceItemFormSet(request.POST or None, instance=instance, prefix="items")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            doc = form.save(commit=False)
            if not doc.pk:
                doc.number = next_document_number(DocumentSequence.DocType.INVOICE, doc.issue_date)
                doc.created_by = request.user
            doc.tax_type = determine_tax_type(company.state_code, doc.client)
            doc.place_of_supply = doc.client.place_of_supply_label
            if not doc.bank_account_id and doc.client.default_bank_account_id:
                doc.bank_account_id = doc.client.default_bank_account_id
            if doc.tax_type == "EXPORT_ZERO":
                doc.lut_number_snapshot = company.lut_number
            doc.save()
            formset.instance = doc
            formset.save()
            apply_document_totals(doc, doc.items.all())
            doc.save()
            sync_checklist_for_invoice(doc)

            # Save or update inline Recurring Schedule
            if form.cleaned_data.get("make_recurring"):
                next_dt = form.cleaned_data["rec_next_run_date"]
                terms_days = max(0, (doc.due_date - doc.issue_date).days)
                RecurringInvoiceSchedule.objects.update_or_create(
                    template_invoice=doc,
                    defaults={
                        "frequency": form.cleaned_data["rec_frequency"] or RecurringInvoiceSchedule.Frequency.MONTHLY,
                        "interval_days": form.cleaned_data.get("rec_interval_days"),
                        "anchor_day": next_dt.day,
                        "next_run_date": next_dt,
                        "end_date": form.cleaned_data.get("rec_end_date"),
                        "max_occurrences": form.cleaned_data.get("rec_max_occurrences"),
                        "delivery_mode": form.cleaned_data["rec_delivery_mode"]
                        or RecurringInvoiceSchedule.DeliveryMode.DRAFT,
                        "refresh_fx_rate": bool(form.cleaned_data.get("rec_refresh_fx_rate")),
                        "payment_terms_days": terms_days,
                        "status": RecurringInvoiceSchedule.Status.ACTIVE,
                        "created_by": request.user,
                    },
                )
            elif hasattr(doc, "recurring_schedule"):
                sched = doc.recurring_schedule
                sched.status = RecurringInvoiceSchedule.Status.CANCELLED
                sched.save(update_fields=["status", "updated_at"])

        messages.success(request, f"Invoice {doc.number} saved.")
        return redirect("billing:invoice_detail", pk=doc.pk)

    return render(
        request,
        "billing/doc_form.html",
        {
            "form": form,
            "formset": formset,
            "doc": instance,
            "doc_kind": "invoice",
            "title": f"Edit {instance.number}" if instance else "New Tax Invoice",
            "list_url_name": "billing:invoice_list",
            "client_meta_json": _client_meta_json(client_qs),
            "currency_meta_json": _currency_meta_json(),
            "company": company,
        },
    )


@permission_required("invoices.view")
def invoice_detail_view(request, pk):
    doc = get_object_or_404(Invoice.objects.select_related("client", "currency", "created_by"), pk=pk)
    company = CompanySettings.load()
    public_url = request.build_absolute_uri(reverse("public_invoice", args=[doc.pk]))
    email_form = SendEmailForm(
        initial={
            "to_email": doc.client.email,
            "cc_emails": doc.client.cc_emails,
            "subject": f"Tax Invoice {doc.number} from {company.company_name}",
            "body": (
                f"Dear {doc.client.contact_person or doc.client.name},\n\n"
                f"Please find attached Tax Invoice {doc.number} for {doc.currency.symbol}{doc.grand_total} "
                f"due on {doc.due_date:%d %b %Y}.\n\n"
                f"View or download online: {public_url}\n\n"
                f"Best regards,\n{company.company_name}"
            ),
        }
    )
    payment_form = InvoicePaymentForm(invoice=doc)
    return render(
        request,
        "billing/doc_detail.html",
        {
            "doc": doc,
            "doc_kind": "invoice",
            "doc_title": "Tax Invoice",
            "edit_url_name": "billing:invoice_edit",
            "pdf_url_name": "billing:invoice_pdf",
            "send_url_name": "billing:invoice_send",
            "delete_url_name": "billing:invoice_delete",
            "public_invoice_url": public_url,
            "can_write": has_permission(request.user, "invoices.write"),
            "can_send": has_permission(request.user, "invoices.send"),
            "can_record_payment": has_permission(request.user, "invoices.payments"),
            "email_form": email_form,
            "payment_form": payment_form,
            "payments": doc.payments.all(),
            "recurring_schedule": getattr(doc, "recurring_schedule", None),
            "company": company,
        },
    )


@permission_required("invoices.view")
def invoice_pdf_view(request, pk):
    doc = get_object_or_404(Invoice, pk=pk)
    pdf_bytes = render_document_pdf(doc, "invoice")
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{doc.number.replace("/", "_")}.pdf"'
    return resp


@permission_required("invoices.send")
def invoice_send_view(request, pk):
    doc = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        form = SendEmailForm(request.POST)
        if form.is_valid():
            from apps.notifications.tasks import send_document_email_task

            send_document_email_task.delay(
                doc_type="INVOICE",
                doc_id=str(doc.pk),
                to_email=form.cleaned_data["to_email"],
                cc_emails=form.cleaned_data["cc_emails"],
                subject=form.cleaned_data["subject"],
                body=form.cleaned_data["body"],
                sent_by_id=request.user.pk,
            )
            if doc.status == Invoice.Status.DRAFT:
                doc.status = Invoice.Status.SENT
            doc.sent_at = timezone.now()
            doc.save(update_fields=["status", "sent_at", "updated_at"])
            messages.success(request, f"Invoice {doc.number} queued for email delivery.")
    return redirect("billing:invoice_detail", pk=doc.pk)


@permission_required("invoices.payments")
def invoice_record_payment_view(request, pk):
    doc = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        form = InvoicePaymentForm(request.POST, invoice=doc)
        if form.is_valid():
            pmt = form.save(commit=False)
            pmt.invoice = doc
            pmt.recorded_by = request.user
            pmt.save()
            sync_checklist_for_invoice_payment(pmt)
            messages.success(request, f"Payment of {doc.currency.symbol}{pmt.amount_received} recorded.")
        else:
            messages.error(request, "Invalid payment details.")
    return redirect("billing:invoice_detail", pk=doc.pk)


@permission_required("invoices.write")
def invoice_delete_view(request, pk):
    doc = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        num = doc.number
        doc.delete()
        messages.success(request, f"Invoice {num} deleted.")
        return redirect("billing:invoice_list")
    return redirect("billing:invoice_detail", pk=doc.pk)


# ===================== BULK ACTIONS =====================
def _apply_doc_filters_from_mapping(mapping, qs):
    q = (mapping.get("q") or "").strip()
    status = (mapping.get("status") or "").strip()
    client_id = (mapping.get("client") or "").strip()
    currency_id = (mapping.get("currency") or "").strip()
    tax_type = (mapping.get("tax_type") or "").strip()
    date_from = (mapping.get("date_from") or "").strip()
    date_to = (mapping.get("date_to") or "").strip()
    if q:
        qs = qs.filter(
            Q(number__icontains=q)
            | Q(client__name__icontains=q)
            | Q(client__company_name__icontains=q)
            | Q(notes__icontains=q)
        )
    if status:
        qs = qs.filter(status=status)
    if client_id.isdigit():
        qs = qs.filter(client_id=int(client_id))
    if currency_id.isdigit():
        qs = qs.filter(currency_id=int(currency_id))
    if tax_type:
        qs = qs.filter(tax_type=tax_type)
    if date_from:
        qs = qs.filter(issue_date__gte=date_from)
    if date_to:
        qs = qs.filter(issue_date__lte=date_to)
    return qs


@login_required
def doc_bulk_action_view(request, doc_kind: str):
    config_map = {
        "invoice": {
            "model": Invoice,
            "task_type": "INVOICE",
            "list_url": "billing:invoice_list",
            "view_perm": "invoices.view",
            "write_perm": "invoices.write",
            "send_perm": "invoices.send",
            "title": "Invoice",
            "scoped": False,
        },
        "quotation": {
            "model": Quotation,
            "task_type": "QUOTATION",
            "list_url": "billing:quotation_list",
            "view_perm": "quotations.view",
            "write_perm": "quotations.write",
            "send_perm": "quotations.send",
            "title": "Quotation",
            "scoped": True,
        },
        "proforma": {
            "model": ProformaInvoice,
            "task_type": "PROFORMA",
            "list_url": "billing:proforma_list",
            "view_perm": "proformas.view",
            "write_perm": "proformas.write",
            "send_perm": "proformas.send",
            "title": "Proforma Invoice",
            "scoped": True,
        },
    }
    cfg = config_map.get(doc_kind)
    if not cfg or request.method != "POST":
        raise Http404("Invalid bulk action.")

    action = request.POST.get("action", "").strip()
    perm_needed = {
        "export_csv": cfg["view_perm"],
        "send_email": cfg["send_perm"],
        "delete": cfg["write_perm"],
    }.get(action)
    if not perm_needed:
        messages.error(request, "Unknown bulk action.")
        return redirect(cfg["list_url"])
    if not has_permission(request.user, perm_needed):
        return render(request, "403.html", {"required_permission": perm_needed}, status=403)

    base_qs = cfg["model"].objects.select_related("client", "currency")
    if cfg["scoped"]:
        base_qs = scope_queryset(request.user, base_qs)

    if request.POST.get("select_all_matching") == "1":
        qs = _apply_doc_filters_from_mapping(request.POST, base_qs)
    else:
        if doc_kind == "invoice":
            import uuid as _uuid

            valid_ids = []
            for raw in request.POST.getlist("selected_ids"):
                try:
                    valid_ids.append(_uuid.UUID(str(raw)))
                except (ValueError, TypeError):
                    continue
            qs = base_qs.filter(pk__in=valid_ids)
        else:
            raw_ids = [i for i in request.POST.getlist("selected_ids") if str(i).isdigit()]
            qs = base_qs.filter(pk__in=[int(i) for i in raw_ids])

    docs = list(qs)
    if not docs:
        messages.warning(request, f"No {cfg['title'].lower()}s selected.")
        return redirect(cfg["list_url"])

    if action == "export_csv":
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = f'attachment; filename="{doc_kind}s_export_{date.today()}.csv"'
        writer = csv.writer(resp)
        headers = [
            "Number",
            "Issue Date",
            "Due/Valid Date",
            "Client",
            "Client Email",
            "GSTIN",
            "Place of Supply",
            "Tax Type",
            "Currency",
            "FX Rate to INR",
            "Subtotal",
            "Discount",
            "Taxable",
            "CGST",
            "SGST",
            "IGST",
            "Grand Total",
            "Grand Total (INR)",
            "Status",
        ]
        if doc_kind == "invoice":
            headers += ["TDS Rate %", "TDS Amount", "Amount Paid", "TDS Deducted", "Balance Due"]
        writer.writerow(headers)
        for d in docs:
            dt_second = getattr(d, "due_date", None) or getattr(d, "valid_until", "")
            row = [
                d.number,
                d.issue_date,
                dt_second,
                str(d.client),
                d.client.email,
                d.client.gstin,
                d.place_of_supply,
                d.tax_type,
                d.currency.code,
                d.exchange_rate_to_inr,
                d.subtotal,
                d.discount_amount,
                d.taxable_total,
                d.cgst_total,
                d.sgst_total,
                d.igst_total,
                d.grand_total,
                d.grand_total_inr,
                d.get_status_display(),
            ]
            if doc_kind == "invoice":
                row += [d.tds_rate, d.tds_amount, d.amount_paid, d.tds_deducted, d.balance_due]
            writer.writerow(row)
        return resp

    if action == "delete":
        count = len(docs)
        qs.delete()
        messages.success(request, f"Deleted {count} {cfg['title'].lower()}{'s' if count != 1 else ''}.")
        return redirect(cfg["list_url"])

    if action == "send_email":
        from apps.notifications.tasks import send_document_email_task

        company = CompanySettings.load()
        queued = 0
        skipped_missing = []
        for d in docs:
            to_email = (d.client.email or "").strip()
            if not to_email:
                skipped_missing.append(d.number)
                continue
            dt_label = ""
            if hasattr(d, "due_date"):
                dt_label = f" due on {d.due_date:%d %b %Y}"
            elif hasattr(d, "valid_until"):
                dt_label = f" valid until {d.valid_until:%d %b %Y}"
            subject = f"{cfg['title']} {d.number} from {company.company_name}"
            extra_link = ""
            if doc_kind == "invoice":
                pub = request.build_absolute_uri(reverse("public_invoice", args=[d.pk]))
                extra_link = f"\n\nView or download online: {pub}"
            body = (
                f"Dear {d.client.contact_person or d.client.name},\n\n"
                f"Please find attached {cfg['title']} {d.number} for {d.currency.symbol}{d.grand_total}{dt_label}.{extra_link}\n\n"
                f"Best regards,\n{company.company_name}"
            )
            send_document_email_task.delay(
                doc_type=cfg["task_type"],
                doc_id=str(d.pk),
                to_email=to_email,
                cc_emails=d.client.cc_emails,
                subject=subject,
                body=body,
                sent_by_id=request.user.pk,
            )
            if d.status == "DRAFT":
                d.status = "SENT"
            d.sent_at = timezone.now()
            d.save(update_fields=["status", "sent_at", "updated_at"])
            queued += 1

        if queued:
            messages.success(request, f"Queued {queued} email(s) via Brevo.")
        if skipped_missing:
            messages.warning(
                request,
                f"Skipped {len(skipped_missing)} document(s) with no client email: {', '.join(skipped_missing[:10])}",
            )
        return redirect(cfg["list_url"])

    return redirect(cfg["list_url"])


# ===================== PUBLIC SHAREABLE INVOICE =====================
def public_invoice_view(request, pk):
    """Public unauthenticated invoice page accessible via UUID link."""
    doc = get_object_or_404(
        Invoice.objects.select_related("client", "currency", "bank_account"),
        pk=pk,
    )
    company = CompanySettings.load()
    bank = doc.bank_account or doc.client.default_bank_account or company.default_bank_account
    return render(
        request,
        "billing/public_invoice.html",
        {
            "doc": doc,
            "company": company,
            "bank": bank,
            "items": doc.items.all(),
        },
    )


def public_invoice_pdf_view(request, pk):
    """Public unauthenticated PDF download via UUID link."""
    doc = get_object_or_404(Invoice.objects.select_related("client", "currency", "bank_account"), pk=pk)
    pdf_bytes = render_document_pdf(doc, "invoice")
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="Invoice_{doc.number.replace("/", "_")}.pdf"'
    return resp


# ===================== RECURRING SCHEDULES =====================
@permission_required("recurring.view")
def recurring_list_view(request):
    schedules = RecurringInvoiceSchedule.objects.select_related(
        "template_invoice", "template_invoice__client", "template_invoice__currency"
    ).prefetch_related("generated_invoices")
    return render(
        request,
        "billing/recurring_list.html",
        {
            "schedules": schedules,
            "can_write": has_permission(request.user, "recurring.write"),
        },
    )


@permission_required("recurring.write")
def recurring_edit_view(request, pk):
    sched = get_object_or_404(RecurringInvoiceSchedule, pk=pk)
    form = RecurringScheduleUpdateForm(request.POST or None, instance=sched)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.anchor_day = obj.next_run_date.day
        obj.save()
        messages.success(request, "Recurring schedule updated.")
        return redirect("billing:recurring_list")
    return render(request, "billing/recurring_form.html", {"form": form, "schedule": sched})


@permission_required("recurring.write")
def recurring_action_view(request, pk, action):
    sched = get_object_or_404(RecurringInvoiceSchedule, pk=pk)
    if request.method == "POST":
        if action == "pause":
            sched.status = RecurringInvoiceSchedule.Status.PAUSED
            sched.save(update_fields=["status", "updated_at"])
            messages.success(request, f"Paused schedule for {sched.template_invoice.number}.")
        elif action == "resume":
            sched.status = RecurringInvoiceSchedule.Status.ACTIVE
            sched.save(update_fields=["status", "updated_at"])
            messages.success(request, f"Resumed schedule for {sched.template_invoice.number}.")
        elif action == "cancel":
            sched.status = RecurringInvoiceSchedule.Status.CANCELLED
            sched.save(update_fields=["status", "updated_at"])
            messages.success(request, f"Cancelled schedule for {sched.template_invoice.number}.")
        elif action == "run_now":
            inv = generate_recurring_invoice(sched, run_date=date.today())
            messages.success(request, f"Generated invoice {inv.number} from recurring schedule.")
            return redirect("billing:invoice_detail", pk=inv.pk)
    return redirect("billing:recurring_list")


# ===================== PAYMENTS RECEIVED =====================
@permission_required("invoices.view")
def payments_received_list_view(request):
    qs = (
        Invoice.objects.select_related("client", "currency")
        .prefetch_related("payments")
        .filter(Q(amount_paid__gt=0) | Q(tds_deducted__gt=0))
        .annotate(last_payment_date=Max("payments__payment_date"))
        .order_by("-last_payment_date", "-issue_date", "-id")
    )

    q = request.GET.get("q", "").strip()
    client_id = request.GET.get("client", "").strip()
    status = request.GET.get("status", "").strip()
    currency_id = request.GET.get("currency", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    if q:
        qs = qs.filter(
            Q(number__icontains=q)
            | Q(client__name__icontains=q)
            | Q(client__company_name__icontains=q)
            | Q(payments__reference_number__icontains=q)
        ).distinct()
    if client_id.isdigit():
        qs = qs.filter(client_id=int(client_id))
    if status in (Invoice.Status.PAID, Invoice.Status.PARTIALLY_PAID):
        qs = qs.filter(status=status)
    if currency_id.isdigit():
        qs = qs.filter(currency_id=int(currency_id))
    if date_from:
        qs = qs.filter(last_payment_date__gte=date_from)
    if date_to:
        qs = qs.filter(last_payment_date__lte=date_to)

    if request.GET.get("export") == "csv":
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="payments_received.csv"'
        writer = csv.writer(resp)
        writer.writerow(
            [
                "Invoice Number",
                "Issue Date",
                "Client",
                "Currency",
                "Invoice Total",
                "Amount Received",
                "TDS Deducted",
                "Balance Due",
                "Last Payment Date",
                "Status",
            ]
        )
        for inv in qs:
            writer.writerow(
                [
                    inv.number,
                    inv.issue_date.isoformat(),
                    str(inv.client),
                    inv.currency.code,
                    inv.grand_total,
                    inv.amount_paid,
                    inv.tds_deducted,
                    inv.balance_due,
                    inv.last_payment_date.isoformat() if inv.last_payment_date else "",
                    inv.get_status_display(),
                ]
            )
        return resp

    currency_totals = (
        qs.order_by()
        .values("currency__code", "currency__symbol")
        .annotate(
            received=Sum("amount_paid"),
            tds=Sum("tds_deducted"),
            balance=Sum("balance_due"),
        )
        .order_by("currency__code")
    )
    inr_expr = ExpressionWrapper(
        F("amount_paid") * F("exchange_rate_to_inr"), output_field=DecimalField(max_digits=18, decimal_places=2)
    )
    tds_inr_expr = ExpressionWrapper(
        F("tds_deducted") * F("exchange_rate_to_inr"), output_field=DecimalField(max_digits=18, decimal_places=2)
    )
    agg = qs.order_by().aggregate(total_received_inr=Sum(inr_expr), total_tds_inr=Sum(tds_inr_expr))
    total_received_inr = agg["total_received_inr"] or Decimal("0.00")
    total_tds_inr = agg["total_tds_inr"] or Decimal("0.00")

    total_count = qs.count()
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))

    filters = {
        "q": q,
        "client": client_id,
        "status": status,
        "currency": currency_id,
        "date_from": date_from,
        "date_to": date_to,
    }
    return render(
        request,
        "billing/payments_received_list.html",
        {
            "page_obj": page_obj,
            "total_count": total_count,
            "total_received_inr": total_received_inr,
            "total_tds_inr": total_tds_inr,
            "currency_totals": currency_totals,
            "clients": Client.objects.all().order_by("name"),
            "currencies": Currency.objects.filter(is_active=True),
            "statuses": [
                (Invoice.Status.PAID, "Paid"),
                (Invoice.Status.PARTIALLY_PAID, "Partially Paid"),
            ],
            "filters": filters,
            "filter_qs": _filter_querystring(request),
        },
    )
