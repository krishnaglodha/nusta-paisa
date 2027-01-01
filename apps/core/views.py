from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import redirect, render

from apps.accounts.permissions import has_permission, permission_required, scope_queryset
from apps.billing.models import Invoice, ProformaInvoice, Quotation, RecurringInvoiceSchedule
from apps.checklist.models import ChecklistItem
from apps.clients.models import Client
from apps.core.forms import CompanyBankAccountForm, CompanySettingsForm, CurrencyForm
from apps.core.models import CompanySettings, Currency
from apps.core.services.exchange_rate import ExchangeRateError, fetch_and_store_rates
from apps.documents.models import FinanceDocument
from apps.vendors.models import Vendor, VendorPayment


@login_required
def dashboard_view(request):
    user = request.user
    today = date.today()
    kpis = []
    attention = []
    quick_actions = []
    recent_items = []
    recent_title = "Recent Activity"
    recent_all_url = ""

    if has_permission(user, "invoices.write"):
        quick_actions.append({"label": "+ New Invoice", "url": "billing:invoice_create", "style": "primary"})
    if has_permission(user, "clients.write"):
        quick_actions.append({"label": "+ New Client", "url": "clients:create", "style": "ghost"})
    if has_permission(user, "quotations.write") and not has_permission(user, "invoices.write"):
        quick_actions.append({"label": "+ New Quotation", "url": "billing:quotation_create", "style": "primary"})
    if has_permission(user, "vendor_payments.write") and not has_permission(user, "invoices.write"):
        quick_actions.append({"label": "+ Vendor Payment", "url": "vendors:payment_create", "style": "primary"})
    if has_permission(user, "checklist.write") and not has_permission(user, "invoices.write"):
        quick_actions.append({"label": "Accounts Checklist", "url": "checklist:list", "style": "primary"})
    if has_permission(user, "documents.write") and len(quick_actions) < 3:
        quick_actions.append({"label": "Upload Statement", "url": "documents:create", "style": "ghost"})

    # Keep KPI strip concise (max 4 clean cards)
    if has_permission(user, "invoices.view"):
        invs = Invoice.objects.exclude(status=Invoice.Status.CANCELLED)
        total_invoiced = invs.aggregate(s=Sum("grand_total_inr"))["s"] or Decimal("0")
        total_outstanding = invs.aggregate(s=Sum("balance_due"))["s"] or Decimal("0")
        overdue_count = invs.filter(status=Invoice.Status.OVERDUE).count()
        recurring_count = RecurringInvoiceSchedule.objects.filter(
            status=RecurringInvoiceSchedule.Status.ACTIVE
        ).count()
        kpis.append({"label": "Invoiced (INR)", "value": total_invoiced, "format": "inr", "accent": "#39C5C7"})
        kpis.append({"label": "Outstanding", "value": total_outstanding, "format": "inr", "accent": "#CBC42B"})
        if overdue_count:
            attention.append(
                {
                    "label": f"{overdue_count} overdue invoice{'s' if overdue_count != 1 else ''}",
                    "url": "/billing/invoices/?status=OVERDUE",
                    "tone": "red",
                }
            )
        if recurring_count:
            attention.append(
                {
                    "label": f"{recurring_count} active recurring schedule{'s' if recurring_count != 1 else ''}",
                    "url": "/billing/recurring/",
                    "tone": "teal",
                }
            )
        recent_title = "Recent Invoices"
        recent_all_url = "billing:invoice_list"
        for inv in Invoice.objects.select_related("client", "currency").order_by("-issue_date", "-created_at")[:5]:
            recent_items.append(
                {
                    "title": f"{inv.number} · {inv.client}",
                    "meta": f"Due {inv.due_date:%d %b %Y}",
                    "amount": inv.grand_total,
                    "symbol": inv.currency.symbol,
                    "status": inv.get_status_display(),
                    "status_code": inv.status,
                    "url": f"/billing/invoices/{inv.pk}/",
                }
            )

    elif has_permission(user, "quotations.view"):
        quotes = scope_queryset(user, Quotation.objects.all())
        pis_cnt = scope_queryset(user, ProformaInvoice.objects.all()).count()
        clients_cnt = scope_queryset(user, Client.objects.all()).count()
        kpis.append({"label": "My Clients", "value": clients_cnt, "format": "int", "accent": "#39C5C7"})
        kpis.append({"label": "Quotations", "value": quotes.count(), "format": "int", "accent": "#CBC42B"})
        kpis.append({"label": "Proforma Invoices", "value": pis_cnt, "format": "int", "accent": "#334155"})
        recent_title = "Recent Quotations"
        recent_all_url = "billing:quotation_list"
        for qt in quotes.select_related("client", "currency").order_by("-issue_date", "-created_at")[:5]:
            recent_items.append(
                {
                    "title": f"{qt.number} · {qt.client}",
                    "meta": f"Valid {qt.valid_until:%d %b %Y}",
                    "amount": qt.grand_total,
                    "symbol": qt.currency.symbol,
                    "status": qt.get_status_display(),
                    "status_code": qt.status,
                    "url": f"/billing/quotations/{qt.pk}/",
                }
            )

    if has_permission(user, "vendor_payments.view") and len(kpis) < 4:
        vps = VendorPayment.objects.exclude(status=VendorPayment.Status.CANCELLED)
        vendor_spend = vps.aggregate(s=Sum("total_bill_inr"))["s"] or Decimal("0")
        unpaid_vp = vps.filter(status__in=[VendorPayment.Status.PENDING, VendorPayment.Status.PARTIALLY_PAID]).count()
        kpis.append({"label": "Vendor Spend (INR)", "value": vendor_spend, "format": "inr", "accent": "#334155"})
        if unpaid_vp:
            attention.append(
                {
                    "label": f"{unpaid_vp} unpaid vendor bill{'s' if unpaid_vp != 1 else ''}",
                    "url": "/vendors/payments/?status=PENDING",
                    "tone": "gold",
                }
            )
        if not recent_items:
            kpis.append(
                {
                    "label": "Active Vendors",
                    "value": Vendor.objects.filter(is_active=True).count(),
                    "format": "int",
                    "accent": "#39C5C7",
                }
            )
            recent_title = "Recent Vendor Payments"
            recent_all_url = "vendors:payment_list"
            for vp in VendorPayment.objects.select_related("vendor", "currency").order_by("-bill_date", "-id")[:5]:
                recent_items.append(
                    {
                        "title": f"{vp.bill_number} · {vp.vendor}",
                        "meta": f"{vp.bill_date:%d %b %Y}",
                        "amount": vp.total_bill_amount,
                        "symbol": vp.currency.symbol,
                        "status": vp.get_status_display(),
                        "status_code": vp.status,
                        "url": f"/vendors/payments/{vp.pk}/edit/",
                    }
                )

    if has_permission(user, "checklist.view"):
        pending_gst = ChecklistItem.objects.filter(gst_status=ChecklistItem.GSTStatus.PENDING).count()
        pending_tds = ChecklistItem.objects.filter(tds_status=ChecklistItem.TDSStatus.PENDING).count()
        total_pending = pending_gst + pending_tds
        if len(kpis) < 4:
            kpis.append({"label": "Checklist Pending", "value": total_pending, "format": "int", "accent": "#CBC42B"})
        if total_pending:
            attention.append(
                {
                    "label": f"{pending_gst} GST & {pending_tds} TDS checklist items pending",
                    "url": "/checklist/?pending=1",
                    "tone": "gold",
                }
            )
        docs_count = FinanceDocument.objects.count()
        if docs_count:
            attention.append(
                {
                    "label": f"{docs_count} document{'s' if docs_count != 1 else ''} in Documentation",
                    "url": "/documents/",
                    "tone": "slate",
                }
            )

    return render(
        request,
        "core/dashboard.html",
        {
            "today": today,
            "kpis": kpis[:4],
            "attention": attention,
            "quick_actions": quick_actions[:3],
            "recent_items": recent_items,
            "recent_title": recent_title,
            "recent_all_url": recent_all_url,
        },
    )


@permission_required("settings.view")
def settings_view(request):
    settings_obj = CompanySettings.load()
    active_tab = request.GET.get("tab", "company")
    form = CompanySettingsForm(instance=settings_obj)
    if request.method == "POST":
        active_tab = request.POST.get("active_tab", "company")
        form = CompanySettingsForm(request.POST, request.FILES, instance=settings_obj)
        if form.is_valid():
            form.save()
            messages.success(request, "Company settings saved successfully.")
            return redirect(f"{request.path}?tab={active_tab}")
        messages.error(request, "Please correct the highlighted errors.")
    return render(
        request,
        "core/settings.html",
        {
            "form": form,
            "settings_obj": settings_obj,
            "active_tab": active_tab,
            "brevo_key_configured": bool(getattr(settings, "BREVO_API_KEY", "").strip()),
            "bank_accounts": settings_obj.bank_accounts.select_related("currency").all(),
            "bank_form": CompanyBankAccountForm(initial={"account_holder_name": settings_obj.company_name}),
        },
    )


@permission_required("settings.write")
def bank_account_create_view(request):
    settings_obj = CompanySettings.load()
    if request.method == "POST":
        form = CompanyBankAccountForm(request.POST)
        if form.is_valid():
            acc = form.save(commit=False)
            acc.company = settings_obj
            acc.save()
            messages.success(request, f"Bank account '{acc.label}' added.")
            return redirect("/settings/?tab=bank")
        return render(
            request,
            "core/bank_account_form.html",
            {"form": form, "title": "Add Bank Account"},
        )
    return redirect("/settings/?tab=bank")


@permission_required("settings.write")
def bank_account_edit_view(request, pk):
    settings_obj = CompanySettings.load()
    acc = settings_obj.bank_accounts.filter(pk=pk).first()
    if not acc:
        messages.error(request, "Bank account not found.")
        return redirect("/settings/?tab=bank")
    form = CompanyBankAccountForm(request.POST or None, instance=acc)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Bank account '{acc.label}' updated.")
        return redirect("/settings/?tab=bank")
    return render(
        request,
        "core/bank_account_form.html",
        {"form": form, "title": f"Edit Bank Account — {acc.label}", "bank_account": acc},
    )


@permission_required("settings.write")
def bank_account_set_default_view(request, pk):
    settings_obj = CompanySettings.load()
    if request.method == "POST":
        acc = settings_obj.bank_accounts.filter(pk=pk).first()
        if acc:
            acc.is_default = True
            acc.is_active = True
            acc.save()
            messages.success(request, f"'{acc.label}' set as default bank account.")
    return redirect("/settings/?tab=bank")


@permission_required("settings.write")
def bank_account_delete_view(request, pk):
    settings_obj = CompanySettings.load()
    if request.method == "POST":
        acc = settings_obj.bank_accounts.filter(pk=pk).first()
        if acc:
            label = acc.label
            was_default = acc.is_default
            acc.delete()
            if was_default:
                nxt = settings_obj.bank_accounts.filter(is_active=True).first()
                if nxt:
                    nxt.is_default = True
                    nxt.save()
            messages.success(request, f"Bank account '{label}' deleted.")
    return redirect("/settings/?tab=bank")


@permission_required("currencies.view")
def currency_list_view(request):
    currencies = Currency.objects.all().order_by("-is_base", "code")
    form = CurrencyForm()
    if request.method == "POST" and has_permission(request.user, "currencies.refresh"):
        form = CurrencyForm(request.POST)
        if form.is_valid():
            cur = form.save(commit=False)
            cur.code = cur.code.upper()
            cur.save()
            messages.success(request, f"Currency {cur.code} added.")
            return redirect("core:currency_list")
    return render(
        request,
        "core/currency_list.html",
        {
            "currencies": currencies,
            "form": form,
            "can_refresh": has_permission(request.user, "currencies.refresh"),
        },
    )


@permission_required("currencies.refresh")
def currency_refresh_view(request):
    if request.method == "POST":
        try:
            result = fetch_and_store_rates()
            count = len(result["updated"])
            messages.success(
                request,
                f"Synced {count} currency rate(s) from ExchangeRate-API (base {result['base_currency']}).",
            )
        except ExchangeRateError as exc:
            messages.error(request, str(exc))
    return redirect("core:currency_list")
