from datetime import date

from django.shortcuts import render

from apps.accounts.permissions import permission_required
from apps.core.constants import MONTH_CHOICES
from apps.core.services.numbering import get_indian_fy, get_indian_fy_bounds

from .services.exporters import export_report_csv, export_report_pdf, export_report_xlsx
from .services.financial import build_monthly_report, build_quarterly_report
from .services.gst import build_gstr1_report, build_gstr3b_report


def _parse_date(val, default):
    try:
        return date.fromisoformat(val)
    except Exception:
        return default


def _handle_export(request, report_data, slug):
    fmt = request.GET.get("export", "").lower()
    if fmt == "csv":
        return export_report_csv(report_data, slug)
    if fmt == "xlsx":
        return export_report_xlsx(report_data, slug)
    if fmt == "pdf":
        return export_report_pdf(report_data, slug)
    return None


@permission_required("reports.view")
def report_index_view(request):
    today = date.today()
    current_fy = get_indian_fy(today)
    fy_start, fy_end = get_indian_fy_bounds(current_fy)
    tab = request.GET.get("tab", "gstr1")

    start_date = _parse_date(request.GET.get("start_date", ""), fy_start)
    end_date = _parse_date(request.GET.get("end_date", ""), today)
    year = int(request.GET.get("year", today.year))
    month = int(request.GET.get("month", today.month))
    fy = request.GET.get("fy", current_fy)
    quarter = int(request.GET.get("quarter", 1))

    if tab == "gstr3b":
        data = build_gstr3b_report(start_date, end_date)
        slug = f"gstr3b_{start_date}_{end_date}"
    elif tab == "monthly":
        data = build_monthly_report(year, month)
        slug = f"monthly_{year}_{month:02d}"
    elif tab == "quarterly":
        data = build_quarterly_report(fy, quarter)
        slug = f"quarterly_{fy}_Q{quarter}"
    else:
        tab = "gstr1"
        data = build_gstr1_report(start_date, end_date)
        slug = f"gstr1_{start_date}_{end_date}"

    export_resp = _handle_export(request, data, slug)
    if export_resp:
        return export_resp

    fys = [f"{y}-{str(y+1)[-2:]}" for y in range(today.year + 1, today.year - 5, -1)]
    return render(
        request,
        "reports/report_index.html",
        {
            "tab": tab,
            "data": data,
            "start_date": start_date,
            "end_date": end_date,
            "year": year,
            "month": month,
            "months": MONTH_CHOICES,
            "fy": fy,
            "fys": fys,
            "quarter": quarter,
            "fy_end": fy_end,
        },
    )
