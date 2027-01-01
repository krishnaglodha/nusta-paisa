import csv
import json
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from .forms import CustomDashboardForm, DashboardWidgetForm
from .models import CustomDashboard, DashboardWidget
from .services import compute_widget_data


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


@login_required
def dashboard_list_view(request):
    dashboards = CustomDashboard.objects.filter(created_by=request.user).prefetch_related("widgets")
    return render(request, "dashboards/dashboard_list.html", {"dashboards": dashboards})


@login_required
def dashboard_create_view(request):
    form = CustomDashboardForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.save(commit=False)
        d.created_by = request.user
        d.save()
        messages.success(request, f"Dashboard '{d.name}' created. Add your first widget!")
        return redirect("dashboards:detail", pk=d.pk)
    return render(request, "dashboards/dashboard_form.html", {"form": form, "title": "Create Custom Dashboard"})


@login_required
def dashboard_edit_view(request, pk):
    dash = get_object_or_404(CustomDashboard, pk=pk, created_by=request.user)
    form = CustomDashboardForm(request.POST or None, instance=dash)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Dashboard updated.")
        return redirect("dashboards:detail", pk=dash.pk)
    return render(
        request, "dashboards/dashboard_form.html", {"form": form, "title": f"Edit — {dash.name}", "dashboard": dash}
    )


@login_required
def dashboard_delete_view(request, pk):
    dash = get_object_or_404(CustomDashboard, pk=pk, created_by=request.user)
    if request.method == "POST":
        name = dash.name
        dash.delete()
        messages.success(request, f"Dashboard '{name}' deleted.")
    return redirect("dashboards:list")


@login_required
def dashboard_detail_view(request, pk):
    dash = get_object_or_404(CustomDashboard, pk=pk, created_by=request.user)
    override_from = _parse_date(request.GET.get("date_from"))
    override_to = _parse_date(request.GET.get("date_to"))

    rendered_widgets = []
    for w in dash.widgets.prefetch_related("currencies", "clients", "vendors"):
        data = compute_widget_data(request.user, w, override_from=override_from, override_to=override_to)
        rendered_widgets.append(
            {
                "widget": w,
                "data": data,
                "data_json": json.dumps(data),
            }
        )

    return render(
        request,
        "dashboards/dashboard_detail.html",
        {
            "dashboard": dash,
            "rendered_widgets": rendered_widgets,
            "date_from": request.GET.get("date_from", ""),
            "date_to": request.GET.get("date_to", ""),
        },
    )


@login_required
def widget_form_view(request, dash_pk, pk=None):
    dash = get_object_or_404(CustomDashboard, pk=dash_pk, created_by=request.user)
    instance = get_object_or_404(DashboardWidget, pk=pk, dashboard=dash) if pk else None
    form = DashboardWidgetForm(request.POST or None, instance=instance, user=request.user)
    if request.method == "POST" and form.is_valid():
        w = form.save(commit=False)
        w.dashboard = dash
        if not w.pk:
            last = dash.widgets.order_by("-sort_order").first()
            w.sort_order = (last.sort_order + 1) if last else 0
        w.save()
        form.save_m2m()
        messages.success(request, f"Widget '{w.title}' saved.")
        return redirect("dashboards:detail", pk=dash.pk)
    return render(
        request,
        "dashboards/widget_form.html",
        {
            "form": form,
            "dashboard": dash,
            "widget": instance,
            "title": f"Edit Widget — {instance.title}" if instance else f"Add Widget to {dash.name}",
        },
    )


@login_required
def widget_delete_view(request, dash_pk, pk):
    dash = get_object_or_404(CustomDashboard, pk=dash_pk, created_by=request.user)
    w = get_object_or_404(DashboardWidget, pk=pk, dashboard=dash)
    if request.method == "POST":
        w.delete()
        messages.success(request, "Widget removed.")
    return redirect("dashboards:detail", pk=dash.pk)


@login_required
def widget_move_view(request, dash_pk, pk, direction):
    dash = get_object_or_404(CustomDashboard, pk=dash_pk, created_by=request.user)
    widgets = list(dash.widgets.order_by("sort_order", "id"))
    idx = next((i for i, w in enumerate(widgets) if w.pk == pk), None)
    if idx is not None and request.method == "POST":
        swap_idx = idx - 1 if direction == "up" else idx + 1
        if 0 <= swap_idx < len(widgets):
            widgets[idx], widgets[swap_idx] = widgets[swap_idx], widgets[idx]
            for pos, w in enumerate(widgets):
                w.sort_order = pos
                w.save(update_fields=["sort_order"])
    return redirect("dashboards:detail", pk=dash.pk)


@login_required
def widget_export_csv_view(request, dash_pk, pk):
    dash = get_object_or_404(CustomDashboard, pk=dash_pk, created_by=request.user)
    w = get_object_or_404(DashboardWidget, pk=pk, dashboard=dash)
    data = compute_widget_data(
        request.user,
        w,
        override_from=_parse_date(request.GET.get("date_from")),
        override_to=_parse_date(request.GET.get("date_to")),
    )
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{w.title.lower().replace(" ", "_")}.csv"'
    writer = csv.writer(resp)
    if data["kind"] == "table":
        writer.writerow(data["headers"])
        writer.writerows(data["rows"])
    elif data["kind"] == "profit":
        writer.writerow(["Currency", "Invoiced", "Received", "Vendor Expense", "Profit"])
        for r in data["rows"]:
            writer.writerow([r["currency"], r["invoiced"], r["received"], r["expense"], r["profit"]])
    elif data["kind"] == "chart":
        writer.writerow(["Label"] + [ds["label"] for ds in data["datasets"]])
        for i, lbl in enumerate(data["labels"]):
            writer.writerow([lbl] + [ds["data"][i] for ds in data["datasets"]])
    return resp
