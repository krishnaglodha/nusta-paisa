from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import has_permission, permission_required
from apps.checklist.services import sync_checklist_for_vendor_payment

from .forms import VendorForm, VendorPaymentForm
from .models import Vendor, VendorPayment


@permission_required("vendors.view")
def vendor_list_view(request):
    qs = Vendor.objects.all()
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(company_name__icontains=q) | Q(gstin__icontains=q))
    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "vendors/vendor_list.html",
        {"page_obj": page_obj, "q": q, "can_write": has_permission(request.user, "vendors.write")},
    )


@permission_required("vendors.write")
def vendor_form_view(request, pk=None):
    instance = get_object_or_404(Vendor, pk=pk) if pk else None
    form = VendorForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        if not obj.pk:
            obj.created_by = request.user
        obj.save()
        messages.success(request, f"Vendor '{obj}' saved.")
        return redirect("vendors:vendor_list")
    return render(
        request,
        "vendors/vendor_form.html",
        {"form": form, "title": f"Edit {instance}" if instance else "Add Vendor", "vendor": instance},
    )


@permission_required("vendors.write")
def vendor_delete_view(request, pk):
    vendor = get_object_or_404(Vendor, pk=pk)
    if request.method == "POST":
        try:
            name = str(vendor)
            vendor.delete()
            messages.success(request, f"Vendor '{name}' deleted.")
        except Exception:
            vendor.is_active = False
            vendor.save(update_fields=["is_active"])
            messages.warning(request, f"Vendor '{vendor}' has payments and was marked inactive.")
    return redirect("vendors:vendor_list")


@permission_required("vendor_payments.view")
def payment_list_view(request):
    qs = VendorPayment.objects.select_related("vendor", "currency", "created_by")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(bill_number__icontains=q) | Q(vendor__name__icontains=q) | Q(reference_number__icontains=q))
    if status:
        qs = qs.filter(status=status)
    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "vendors/payment_list.html",
        {
            "page_obj": page_obj,
            "q": q,
            "status_filter": status,
            "statuses": VendorPayment.Status.choices,
            "can_write": has_permission(request.user, "vendor_payments.write"),
        },
    )


@permission_required("vendor_payments.write")
def payment_form_view(request, pk=None):
    instance = get_object_or_404(VendorPayment, pk=pk) if pk else None
    form = VendorPaymentForm(request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        if not obj.pk:
            obj.created_by = request.user
        obj.save()
        sync_checklist_for_vendor_payment(obj)
        messages.success(request, f"Vendor payment '{obj.bill_number}' saved and synced to Accounts Checklist.")
        return redirect("vendors:payment_list")
    return render(
        request,
        "vendors/payment_form.html",
        {
            "form": form,
            "title": f"Edit Bill {instance.bill_number}" if instance else "Record Vendor Payment",
            "payment": instance,
        },
    )


@permission_required("vendor_payments.write")
def payment_delete_view(request, pk):
    obj = get_object_or_404(VendorPayment, pk=pk)
    if request.method == "POST":
        num = obj.bill_number
        obj.delete()
        messages.success(request, f"Vendor payment '{num}' deleted.")
    return redirect("vendors:payment_list")
