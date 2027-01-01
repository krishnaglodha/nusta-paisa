import csv
from datetime import date

from django.contrib import messages
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import permission_required
from apps.core.constants import MONTH_CHOICES
from apps.core.services.numbering import get_indian_fy

from .models import ChecklistItem
from .services import sync_all_checklist_items


def _filtered_queryset(request):
    qs = ChecklistItem.objects.select_related(
        "invoice", "invoice__currency", "vendor_payment", "vendor_payment__currency", "updated_by"
    )
    direction = request.GET.get("direction", "").strip()
    fy = request.GET.get("fy", "").strip()
    month = request.GET.get("month", "").strip()
    pending_only = request.GET.get("pending", "") == "1"
    show_na = request.GET.get("show_na", "") == "1"
    q = request.GET.get("q", "").strip()
    if direction:
        qs = qs.filter(direction=direction)
    if fy:
        qs = qs.filter(financial_year=fy)
    if month.isdigit():
        qs = qs.filter(period_month=int(month))
    if pending_only:
        qs = qs.filter(Q(gst_status=ChecklistItem.GSTStatus.PENDING) | Q(tds_status=ChecklistItem.TDSStatus.PENDING))
    elif not show_na:
        # Hide rows where neither GST nor TDS applies (e.g., 0% LUT export invoices with no TDS)
        qs = qs.exclude(
            gst_status=ChecklistItem.GSTStatus.NOT_APPLICABLE,
            tds_status=ChecklistItem.TDSStatus.NOT_APPLICABLE,
        )
    if q:
        qs = qs.filter(Q(party_name__icontains=q) | Q(document_number__icontains=q) | Q(party_gstin__icontains=q))
    return qs


@permission_required("checklist.view")
def checklist_list_view(request):
    qs = _filtered_queryset(request)
    summary = {
        "total": qs.count(),
        "pending_gst": qs.filter(gst_status=ChecklistItem.GSTStatus.PENDING).count(),
        "pending_tds": qs.filter(tds_status=ChecklistItem.TDSStatus.PENDING).count(),
        "gst_pending_sum": qs.filter(gst_status=ChecklistItem.GSTStatus.PENDING).aggregate(s=Sum("gst_amount_inr"))[
            "s"
        ]
        or 0,
        "tds_pending_sum": qs.filter(tds_status=ChecklistItem.TDSStatus.PENDING).aggregate(s=Sum("tds_amount_inr"))[
            "s"
        ]
        or 0,
    }
    fys = sorted(
        set(list(ChecklistItem.objects.values_list("financial_year", flat=True)) + [get_indian_fy()]),
        reverse=True,
    )
    return render(
        request,
        "checklist/checklist_list.html",
        {
            "items": qs,
            "summary": summary,
            "fys": fys,
            "months": MONTH_CHOICES,
            "gst_statuses": ChecklistItem.GSTStatus.choices,
            "tds_statuses": ChecklistItem.TDSStatus.choices,
            "directions": ChecklistItem.Direction.choices,
            "filters": {
                "direction": request.GET.get("direction", ""),
                "fy": request.GET.get("fy", ""),
                "month": request.GET.get("month", ""),
                "pending": request.GET.get("pending", ""),
                "show_na": request.GET.get("show_na", ""),
                "q": request.GET.get("q", ""),
            },
        },
    )


@permission_required("checklist.write")
def checklist_update_view(request, pk):
    item = get_object_or_404(ChecklistItem, pk=pk)
    if request.method == "POST":
        if "gst_status" in request.POST:
            item.gst_status = request.POST["gst_status"]
            if (
                item.gst_status in (ChecklistItem.GSTStatus.FILED, ChecklistItem.GSTStatus.RECONCILED)
                and not item.gst_completed_date
            ):
                item.gst_completed_date = date.today()
        if "tds_status" in request.POST:
            item.tds_status = request.POST["tds_status"]
            if (
                item.tds_status in (ChecklistItem.TDSStatus.DEPOSITED, ChecklistItem.TDSStatus.VERIFIED_26AS)
                and not item.tds_completed_date
            ):
                item.tds_completed_date = date.today()
        if "gst_reference" in request.POST:
            item.gst_reference = request.POST["gst_reference"].strip()
        if "tds_reference" in request.POST:
            item.tds_reference = request.POST["tds_reference"].strip()
        if "notes" in request.POST:
            item.notes = request.POST["notes"].strip()
        item.updated_by = request.user
        item.save()
        messages.success(request, f"Updated checklist status for {item.document_number}.")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    return redirect(next_url or "checklist:list")


@permission_required("checklist.write")
def checklist_sync_view(request):
    if request.method == "POST":
        res = sync_all_checklist_items()
        messages.success(
            request,
            f"Checklist synced: {res['invoices_synced']} invoices and {res['vendor_payments_synced']} vendor payments.",
        )
    return redirect("checklist:list")


@permission_required("checklist.view")
def checklist_export_csv_view(request):
    qs = _filtered_queryset(request)
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="accounts_checklist.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "Direction",
            "FY",
            "Period",
            "Date",
            "Document #",
            "Party",
            "GSTIN",
            "Taxable (INR)",
            "GST (INR)",
            "GST Status",
            "GST Ref",
            "TDS (INR)",
            "TDS Status",
            "TDS Ref",
            "Payment Status",
            "Notes",
        ]
    )
    for i in qs:
        writer.writerow(
            [
                i.direction,
                i.financial_year,
                i.period_label,
                i.transaction_date,
                i.document_number,
                i.party_name,
                i.party_gstin,
                i.taxable_amount_inr,
                i.gst_amount_inr,
                i.get_gst_status_display(),
                i.gst_reference,
                i.tds_amount_inr,
                i.get_tds_status_display(),
                i.tds_reference,
                i.payment_status,
                i.notes,
            ]
        )
    return response
