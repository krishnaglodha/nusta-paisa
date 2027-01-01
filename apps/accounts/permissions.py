from functools import wraps

from django.shortcuts import render

from .models import User

R = User.Role

# Single centralized RBAC matrix used by Django views, sidebar nav, AND MCP server.
PERMISSIONS: dict[str, set[str]] = {
    # Dashboard
    "dashboard.view": {R.CEO, R.VENDOR_MANAGER, R.CA, R.SALES},
    # Clients (Sales scoped to own records)
    "clients.view": {R.CEO, R.SALES},
    "clients.write": {R.CEO, R.SALES},
    "clients.delete": {R.CEO, R.SALES},
    # Currencies & FX rates
    "currencies.view": {R.CEO, R.CA, R.SALES},
    "currencies.refresh": {R.CEO},
    # Quotations (Sales scoped to own records; CA read-only)
    "quotations.view": {R.CEO, R.CA, R.SALES},
    "quotations.write": {R.CEO, R.SALES},
    "quotations.send": {R.CEO, R.SALES},
    "quotations.convert_proforma": {R.CEO, R.SALES},
    "quotations.convert_invoice": {R.CEO},
    # Proforma Invoices (Sales scoped to own records; CA read-only)
    "proformas.view": {R.CEO, R.CA, R.SALES},
    "proformas.write": {R.CEO, R.SALES},
    "proformas.send": {R.CEO, R.SALES},
    "proformas.convert_invoice": {R.CEO},
    # Tax Invoices & Payments
    "invoices.view": {R.CEO, R.CA},
    "invoices.write": {R.CEO},
    "invoices.send": {R.CEO},
    "invoices.payments": {R.CEO},
    # Recurring Invoices
    "recurring.view": {R.CEO, R.CA},
    "recurring.write": {R.CEO},
    # Vendors & Vendor Payments
    "vendors.view": {R.CEO, R.VENDOR_MANAGER, R.CA},
    "vendors.write": {R.CEO, R.VENDOR_MANAGER},
    "vendor_payments.view": {R.CEO, R.VENDOR_MANAGER, R.CA},
    "vendor_payments.write": {R.CEO, R.VENDOR_MANAGER},
    # Accounts Checklist (GST & TDS tracking for CA & CEO)
    "checklist.view": {R.CEO, R.CA},
    "checklist.write": {R.CEO, R.CA},
    # Documentation (Bank statements & finance docs — CEO & CA both full CRUD)
    "documents.view": {R.CEO, R.CA},
    "documents.write": {R.CEO, R.CA},
    "documents.delete": {R.CEO, R.CA},
    # Reports & Exports
    "reports.view": {R.CEO, R.CA},
    "reports.export": {R.CEO, R.CA},
    # Settings & Users
    "settings.view": {R.CEO},
    "settings.write": {R.CEO},
    "users.manage": {R.CEO},
    # Email Logs
    "emails.view": {R.CEO, R.CA, R.SALES},
    # MCP API tokens
    "tokens.manage_own": {R.CEO, R.VENDOR_MANAGER, R.CA, R.SALES},
    "tokens.manage_all": {R.CEO},
}


def has_permission(user, action: str) -> bool:
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    allowed = PERMISSIONS.get(action, set())
    return user.role in allowed


def scope_queryset(user, queryset, owner_field: str = "created_by", read_permission: str | None = None):
    """Apply role-based record scoping. Sales only see records they created."""
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if read_permission and not has_permission(user, read_permission):
        return queryset.none()
    if user.is_superuser or user.role in (R.CEO, R.CA, R.VENDOR_MANAGER):
        return queryset
    if user.role == R.SALES:
        return queryset.filter(**{owner_field: user})
    return queryset.none()


def permission_required(action: str):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from django.contrib.auth.views import redirect_to_login

                return redirect_to_login(request.get_full_path())
            if not has_permission(request.user, action):
                return render(
                    request,
                    "403.html",
                    {"required_permission": action},
                    status=403,
                )
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
