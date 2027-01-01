from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q

from apps.accounts.permissions import has_permission, scope_queryset
from apps.billing.models import Invoice, ProformaInvoice, Quotation
from apps.dashboards.models import DashboardWidget
from apps.vendors.models import VendorPayment

TWO_DP = Decimal("0.01")
SERIES_PALETTE = ["#39C5C7", "#CBC42B", "#334155", "#6366F1", "#10B981", "#F97316", "#EC4899"]


def _q2(val) -> Decimal:
    return Decimal(str(val or 0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def allowed_data_sources_for_user(user) -> list[tuple[str, str]]:
    """Return data sources permitted by user's role."""
    choices = []
    if has_permission(user, "invoices.view"):
        choices.append((DashboardWidget.DataSource.INVOICE, "Tax Invoices"))
    if has_permission(user, "proformas.view"):
        choices.append((DashboardWidget.DataSource.PROFORMA, "Proforma Invoices"))
    if has_permission(user, "quotations.view"):
        choices.append((DashboardWidget.DataSource.QUOTATION, "Quotations"))
    if has_permission(user, "vendor_payments.view"):
        choices.append((DashboardWidget.DataSource.VENDOR_PAYMENT, "Vendor Payments"))
    if has_permission(user, "invoices.view") and has_permission(user, "vendor_payments.view"):
        choices.append((DashboardWidget.DataSource.PROFIT, "Profit (Invoices Received − Vendor Expenses)"))
    return choices


def _apply_currency_filter(qs, widget: DashboardWidget):
    mode = widget.currency_mode
    if mode == DashboardWidget.CurrencyMode.INR_ONLY:
        return qs.filter(currency__code="INR")
    if mode == DashboardWidget.CurrencyMode.NON_INR:
        return qs.exclude(currency__code="INR")
    if mode == DashboardWidget.CurrencyMode.SPECIFIC:
        cur_ids = list(widget.currencies.values_list("id", flat=True))
        if cur_ids:
            return qs.filter(currency_id__in=cur_ids)
    return qs


def _date_bounds(widget: DashboardWidget, override_from=None, override_to=None):
    d_from = override_from or widget.date_from or widget.dashboard.default_date_from
    d_to = override_to or widget.date_to or widget.dashboard.default_date_to
    return d_from, d_to


def _get_billing_qs(user, widget: DashboardWidget, source: str, d_from, d_to):
    if source == DashboardWidget.DataSource.INVOICE:
        if not has_permission(user, "invoices.view"):
            return Invoice.objects.none()
        qs = Invoice.objects.select_related("client", "currency")
    elif source == DashboardWidget.DataSource.PROFORMA:
        if not has_permission(user, "proformas.view"):
            return ProformaInvoice.objects.none()
        qs = scope_queryset(user, ProformaInvoice.objects.select_related("client", "currency"))
    else:
        if not has_permission(user, "quotations.view"):
            return Quotation.objects.none()
        qs = scope_queryset(user, Quotation.objects.select_related("client", "currency"))

    qs = _apply_currency_filter(qs, widget)
    client_ids = list(widget.clients.values_list("id", flat=True))
    if client_ids:
        qs = qs.filter(client_id__in=client_ids)
    if widget.statuses:
        qs = qs.filter(status__in=widget.statuses)
    if d_from:
        qs = qs.filter(issue_date__gte=d_from)
    if d_to:
        qs = qs.filter(issue_date__lte=d_to)
    return qs


def _get_vendor_payment_qs(user, widget: DashboardWidget, d_from, d_to, ignore_status=False):
    if not has_permission(user, "vendor_payments.view"):
        return VendorPayment.objects.none()
    qs = VendorPayment.objects.select_related("vendor", "client", "currency")
    qs = _apply_currency_filter(qs, widget)

    vendor_ids = list(widget.vendors.values_list("id", flat=True))
    client_ids = list(widget.clients.values_list("id", flat=True))

    # Allow linking vendor payments by explicit vendor selection OR tagged client (OR both!)
    if vendor_ids and client_ids:
        qs = qs.filter(Q(vendor_id__in=vendor_ids) | Q(client_id__in=client_ids))
    elif vendor_ids:
        qs = qs.filter(vendor_id__in=vendor_ids)
    elif client_ids:
        qs = qs.filter(client_id__in=client_ids)

    if widget.statuses and not ignore_status:
        valid_vp_statuses = [s for s in widget.statuses if s in dict(VendorPayment.Status.choices)]
        if valid_vp_statuses:
            qs = qs.filter(status__in=valid_vp_statuses)
    if d_from:
        qs = qs.filter(bill_date__gte=d_from)
    if d_to:
        qs = qs.filter(bill_date__lte=d_to)
    return qs


def _doc_metric_value(obj, metric: str, source: str) -> Decimal:
    if metric == DashboardWidget.Metric.COUNT:
        return Decimal("1")
    if source == DashboardWidget.DataSource.VENDOR_PAYMENT:
        if metric == DashboardWidget.Metric.SUM_PAID:
            return _q2(obj.amount_paid)
        if metric == DashboardWidget.Metric.SUM_BALANCE:
            return _q2(max(Decimal("0"), obj.net_payable - obj.amount_paid))
        if metric == DashboardWidget.Metric.SUM_TAX:
            return _q2(obj.gst_itc_total)
        if metric == DashboardWidget.Metric.SUM_TDS:
            return _q2(obj.tds_amount)
        return _q2(obj.total_bill_amount)
    # Billing docs
    if metric == DashboardWidget.Metric.SUM_PAID:
        return _q2(getattr(obj, "amount_paid", 0))
    if metric == DashboardWidget.Metric.SUM_BALANCE:
        return _q2(getattr(obj, "balance_due", 0))
    if metric == DashboardWidget.Metric.SUM_TAX:
        return _q2(obj.tax_total)
    if metric == DashboardWidget.Metric.SUM_TDS:
        return _q2(getattr(obj, "tds_amount", 0))
    return _q2(obj.grand_total)


def _group_label(obj, group_by: str, source: str) -> tuple[str, str]:
    """Return (sort_key, display_label)."""
    dt = obj.bill_date if source == DashboardWidget.DataSource.VENDOR_PAYMENT else obj.issue_date
    if group_by == DashboardWidget.GroupBy.MONTH:
        return dt.strftime("%Y-%m"), dt.strftime("%b %Y")
    if group_by == DashboardWidget.GroupBy.QUARTER:
        q = ((dt.month - 1) // 3) + 1
        return f"{dt.year}-Q{q}", f"Q{q} {dt.year}"
    if group_by == DashboardWidget.GroupBy.CLIENT:
        if source == DashboardWidget.DataSource.VENDOR_PAYMENT:
            name = str(obj.client) if obj.client else "Untagged"
        else:
            name = str(obj.client)
        return name.lower(), name
    if group_by == DashboardWidget.GroupBy.VENDOR:
        if source == DashboardWidget.DataSource.VENDOR_PAYMENT:
            name = str(obj.vendor)
            return name.lower(), name
        return "—", "—"
    if group_by == DashboardWidget.GroupBy.STATUS:
        return obj.status, obj.get_status_display()
    if group_by == DashboardWidget.GroupBy.CURRENCY:
        code = obj.currency.code
        return code, code
    return "total", "Total"


def _compute_profit_data(user, widget: DashboardWidget, d_from, d_to) -> dict:
    """
    Profit grouped strictly per currency (NO INR conversion):
        received[currency] = sum(Invoice.amount_paid)
        expense[currency]  = sum(VendorPayment.total_bill_amount)
        profit[currency]   = received - expense
    """
    invs = _get_billing_qs(user, widget, DashboardWidget.DataSource.INVOICE, d_from, d_to).exclude(
        status=Invoice.Status.CANCELLED
    )
    vps = _get_vendor_payment_qs(user, widget, d_from, d_to, ignore_status=True).exclude(
        status=VendorPayment.Status.CANCELLED
    )

    symbols: dict[str, str] = {}
    received = defaultdict(Decimal)
    invoiced = defaultdict(Decimal)
    expense = defaultdict(Decimal)

    for inv in invs:
        code = inv.currency.code
        symbols[code] = inv.currency.symbol
        received[code] += _q2(inv.amount_paid)
        invoiced[code] += _q2(inv.grand_total)

    for vp in vps:
        code = vp.currency.code
        symbols[code] = vp.currency.symbol
        expense[code] += _q2(vp.total_bill_amount)

    codes = sorted(set(received.keys()) | set(expense.keys()))
    rows = []
    for code in codes:
        rec = _q2(received[code])
        exp = _q2(expense[code])
        rows.append(
            {
                "currency": code,
                "symbol": symbols.get(code, ""),
                "invoiced": str(_q2(invoiced[code])),
                "received": str(rec),
                "expense": str(exp),
                "profit": str(_q2(rec - exp)),
                "is_negative": (rec - exp) < 0,
            }
        )

    return {"kind": "profit", "rows": rows, "invoice_count": len(list(invs)), "vendor_payment_count": len(list(vps))}


def compute_widget_data(user, widget: DashboardWidget, override_from=None, override_to=None) -> dict:
    d_from, d_to = _date_bounds(widget, override_from, override_to)
    src = widget.data_source
    allowed_keys = {k for k, _ in allowed_data_sources_for_user(user)}
    if src not in allowed_keys:
        return {"kind": "forbidden", "message": "Your role cannot access this data source."}

    if src == DashboardWidget.DataSource.PROFIT or widget.widget_type == DashboardWidget.WidgetType.PROFIT:
        return _compute_profit_data(user, widget, d_from, d_to)

    if src == DashboardWidget.DataSource.VENDOR_PAYMENT:
        qs = _get_vendor_payment_qs(user, widget, d_from, d_to)
        records = list(qs.order_by("-bill_date", "-id"))
    else:
        qs = _get_billing_qs(user, widget, src, d_from, d_to)
        records = list(qs.order_by("-issue_date", "-id"))

    # TABLE widget
    if widget.widget_type == DashboardWidget.WidgetType.TABLE:
        limit = min(max(1, widget.row_limit or 25), 200)
        if src == DashboardWidget.DataSource.VENDOR_PAYMENT:
            headers = ["Bill #", "Date", "Vendor", "Client Tag", "Currency", "Total", "Paid", "TDS", "Status"]
            rows = [
                [
                    r.bill_number,
                    str(r.bill_date),
                    str(r.vendor),
                    str(r.client) if r.client else "—",
                    r.currency.code,
                    f"{r.currency.symbol}{_q2(r.total_bill_amount)}",
                    f"{r.currency.symbol}{_q2(r.amount_paid)}",
                    f"{r.currency.symbol}{_q2(r.tds_amount)}",
                    r.get_status_display(),
                ]
                for r in records[:limit]
            ]
        else:
            headers = ["Number", "Date", "Client", "Currency", "Total", "Tax", "Status"]
            if src == DashboardWidget.DataSource.INVOICE:
                headers = ["Number", "Date", "Client", "Currency", "Total", "Paid", "Balance", "Status"]
            rows = []
            for r in records[:limit]:
                if src == DashboardWidget.DataSource.INVOICE:
                    rows.append(
                        [
                            r.number,
                            str(r.issue_date),
                            str(r.client),
                            r.currency.code,
                            f"{r.currency.symbol}{_q2(r.grand_total)}",
                            f"{r.currency.symbol}{_q2(r.amount_paid)}",
                            f"{r.currency.symbol}{_q2(r.balance_due)}",
                            r.get_status_display(),
                        ]
                    )
                else:
                    rows.append(
                        [
                            r.number,
                            str(r.issue_date),
                            str(r.client),
                            r.currency.code,
                            f"{r.currency.symbol}{_q2(r.grand_total)}",
                            f"{r.currency.symbol}{_q2(r.tax_total)}",
                            r.get_status_display(),
                        ]
                    )
        return {"kind": "table", "headers": headers, "rows": rows, "total_matching": len(records)}

    # KPI widget (grouped strictly per currency without INR conversion!)
    if widget.widget_type == DashboardWidget.WidgetType.KPI:
        if widget.metric == DashboardWidget.Metric.COUNT:
            by_cur = defaultdict(int)
            for r in records:
                by_cur[r.currency.code] += 1
            return {
                "kind": "kpi",
                "is_count": True,
                "primary": str(len(records)),
                "breakdown": [{"currency": k, "symbol": "", "value": str(v)} for k, v in sorted(by_cur.items())],
            }
        sums = defaultdict(Decimal)
        syms = {}
        for r in records:
            c = r.currency.code
            syms[c] = r.currency.symbol
            sums[c] += _doc_metric_value(r, widget.metric, src)
        items = [{"currency": k, "symbol": syms[k], "value": str(_q2(v))} for k, v in sorted(sums.items())]
        return {"kind": "kpi", "is_count": False, "items": items, "total_records": len(records)}

    # Chart widgets (BAR / LINE / DOUGHNUT) — separate dataset per currency!
    buckets = {}  # sort_key -> display_label
    cur_data = defaultdict(lambda: defaultdict(Decimal))  # currency_code -> sort_key -> value
    syms = {}

    for r in records:
        skey, label = _group_label(r, widget.group_by, src)
        buckets[skey] = label
        code = "Count" if widget.metric == DashboardWidget.Metric.COUNT else r.currency.code
        syms[code] = "" if widget.metric == DashboardWidget.Metric.COUNT else r.currency.symbol
        cur_data[code][skey] += _doc_metric_value(r, widget.metric, src)

    sorted_keys = sorted(buckets.keys())
    labels = [buckets[k] for k in sorted_keys]

    if widget.widget_type == DashboardWidget.WidgetType.DOUGHNUT:
        # Combine single dataset with currency-labelled segments when multiple currencies exist
        d_labels, d_vals, d_colors = [], [], []
        idx = 0
        for code in sorted(cur_data.keys()):
            for k in sorted_keys:
                v = cur_data[code].get(k, Decimal("0"))
                if v > 0:
                    lbl = buckets[k] if len(cur_data) == 1 else f"{buckets[k]} ({code})"
                    d_labels.append(lbl)
                    d_vals.append(float(_q2(v)))
                    d_colors.append(SERIES_PALETTE[idx % len(SERIES_PALETTE)])
                    idx += 1
        return {
            "kind": "chart",
            "chart_type": "doughnut",
            "labels": d_labels,
            "datasets": [{"label": widget.get_metric_display(), "data": d_vals, "backgroundColor": d_colors}],
        }

    datasets = []
    for idx, code in enumerate(sorted(cur_data.keys())):
        color = SERIES_PALETTE[idx % len(SERIES_PALETTE)]
        ds_label = widget.get_metric_display() if code == "Count" else f"{code} ({syms[code].strip()})"
        datasets.append(
            {
                "label": ds_label,
                "data": [float(_q2(cur_data[code].get(k, Decimal("0")))) for k in sorted_keys],
                "backgroundColor": color,
                "borderColor": color,
                "borderRadius": 6 if widget.widget_type == DashboardWidget.WidgetType.BAR else 0,
                "tension": 0.3,
                "fill": False,
            }
        )

    return {
        "kind": "chart",
        "chart_type": "line" if widget.widget_type == DashboardWidget.WidgetType.LINE else "bar",
        "labels": labels,
        "datasets": datasets,
        "total_records": len(records),
    }
