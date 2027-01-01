from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.accounts.permissions import has_permission, permission_required, scope_queryset
from apps.billing.models import Invoice, ProformaInvoice, Quotation
from apps.core.models import Currency

from .forms import ClientForm
from .models import Client


def _get_scoped_client(user, pk):
    qs = scope_queryset(user, Client.objects.select_related("currency", "created_by"))
    client = qs.filter(pk=pk).first()
    if not client:
        raise Http404("Client not found or access denied.")
    return client


@permission_required("clients.view")
def client_list_view(request):
    base_qs = scope_queryset(request.user, Client.objects.select_related("currency", "created_by"))
    active_count = base_qs.filter(is_active=True).count()
    archived_count = base_qs.filter(is_active=False).count()

    status_filter = request.GET.get("status", "active").strip().lower()
    if status_filter not in ("active", "archived", "all"):
        status_filter = "active"

    qs = base_qs
    if status_filter == "active":
        qs = qs.filter(is_active=True)
    elif status_filter == "archived":
        qs = qs.filter(is_active=False)

    q = request.GET.get("q", "").strip()
    currency_id = request.GET.get("currency", "").strip()
    treatment = request.GET.get("treatment", "").strip()
    if q:
        qs = qs.filter(
            Q(name__icontains=q) | Q(company_name__icontains=q) | Q(email__icontains=q) | Q(gstin__icontains=q)
        )
    if currency_id:
        qs = qs.filter(currency_id=currency_id)
    if treatment:
        qs = qs.filter(gst_treatment=treatment)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "clients/client_list.html",
        {
            "page_obj": page_obj,
            "currencies": Currency.objects.filter(is_active=True),
            "treatments": Client.GSTTreatment.choices,
            "q": q,
            "currency_id": currency_id,
            "treatment": treatment,
            "status_filter": status_filter,
            "active_count": active_count,
            "archived_count": archived_count,
        },
    )


@permission_required("clients.write")
def client_create_view(request):
    form = ClientForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        client = form.save(commit=False)
        client.created_by = request.user
        client.save()
        messages.success(request, f"Client '{client}' created.")
        return redirect("clients:detail", pk=client.pk)
    return render(request, "clients/client_form.html", {"form": form, "title": "Add Client"})


@permission_required("clients.view")
def client_detail_view(request, pk):
    client = _get_scoped_client(request.user, pk)
    quotations = (
        scope_queryset(request.user, Quotation.objects.filter(client=client))
        .exclude(status=Quotation.Status.CONVERTED)
        .order_by("-issue_date")[:10]
    )
    proformas = (
        scope_queryset(request.user, ProformaInvoice.objects.filter(client=client))
        .exclude(status=ProformaInvoice.Status.CONVERTED)
        .order_by("-issue_date")[:10]
    )
    invoices = (
        Invoice.objects.filter(client=client).order_by("-issue_date")[:10]
        if has_permission(request.user, "invoices.view")
        else []
    )
    return render(
        request,
        "clients/client_detail.html",
        {"client": client, "quotations": quotations, "proformas": proformas, "invoices": invoices},
    )


@permission_required("clients.write")
def client_edit_view(request, pk):
    client = _get_scoped_client(request.user, pk)
    form = ClientForm(request.POST or None, instance=client)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Client '{client}' updated.")
        return redirect("clients:detail", pk=client.pk)
    return render(
        request, "clients/client_form.html", {"form": form, "title": f"Edit Client — {client}", "client": client}
    )


@permission_required("clients.write")
def client_archive_view(request, pk):
    client = _get_scoped_client(request.user, pk)
    if request.method == "POST":
        client.is_active = False
        client.save(update_fields=["is_active"])
        messages.success(request, f"Client '{client}' archived.")
        if request.POST.get("next") == "detail":
            return redirect("clients:detail", pk=client.pk)
        return redirect("clients:list")
    return redirect("clients:detail", pk=client.pk)


@permission_required("clients.write")
def client_unarchive_view(request, pk):
    client = _get_scoped_client(request.user, pk)
    if request.method == "POST":
        client.is_active = True
        client.save(update_fields=["is_active"])
        messages.success(request, f"Client '{client}' restored.")
        if request.POST.get("next") == "detail":
            return redirect("clients:detail", pk=client.pk)
        return redirect(f"{reverse('clients:list')}?status=archived")
    return redirect("clients:detail", pk=client.pk)


@permission_required("clients.delete")
def client_delete_view(request, pk):
    client = _get_scoped_client(request.user, pk)
    if request.method == "POST":
        try:
            name = str(client)
            client.delete()
            messages.success(request, f"Client '{name}' deleted.")
            return redirect("clients:list")
        except Exception:
            client.is_active = False
            client.save(update_fields=["is_active"])
            messages.warning(request, f"Client '{client}' has linked documents, so it was archived instead.")
            return redirect("clients:list")
    return render(request, "clients/client_confirm_delete.html", {"client": client})
