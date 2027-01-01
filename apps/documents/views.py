from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import permission_required
from apps.core.constants import MONTH_CHOICES
from apps.core.services.numbering import get_indian_fy

from .forms import FinanceDocumentForm
from .models import FinanceDocument


@permission_required("documents.view")
def document_list_view(request):
    qs = FinanceDocument.objects.select_related("uploaded_by")
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    fy = request.GET.get("fy", "").strip()
    month = request.GET.get("month", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(bank_account_label__icontains=q) | Q(description__icontains=q))
    if category:
        qs = qs.filter(category=category)
    if fy:
        qs = qs.filter(financial_year=fy)
    if month.isdigit():
        qs = qs.filter(statement_month=int(month))

    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    fys = sorted(
        set(list(FinanceDocument.objects.values_list("financial_year", flat=True)) + [get_indian_fy()]),
        reverse=True,
    )
    return render(
        request,
        "documents/document_list.html",
        {
            "page_obj": page_obj,
            "categories": FinanceDocument.Category.choices,
            "months": MONTH_CHOICES,
            "fys": fys,
            "filters": {"q": q, "category": category, "fy": fy, "month": month},
        },
    )


@permission_required("documents.write")
def document_form_view(request, pk=None):
    instance = get_object_or_404(FinanceDocument, pk=pk) if pk else None
    form = FinanceDocumentForm(request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        doc = form.save(commit=False)
        if not doc.pk:
            doc.uploaded_by = request.user
        doc.save()
        messages.success(request, f"Document '{doc.title}' saved.")
        return redirect("documents:list")
    return render(
        request,
        "documents/document_form.html",
        {
            "form": form,
            "doc": instance,
            "title": f"Edit {instance.title}" if instance else "Upload Document / Bank Statement",
        },
    )


@permission_required("documents.view")
def document_download_view(request, pk):
    doc = get_object_or_404(FinanceDocument, pk=pk)
    if not doc.file:
        raise Http404("File missing.")
    return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.filename)


@permission_required("documents.delete")
def document_delete_view(request, pk):
    doc = get_object_or_404(FinanceDocument, pk=pk)
    if request.method == "POST":
        title = doc.title
        if doc.file:
            doc.file.delete(save=False)
        doc.delete()
        messages.success(request, f"Document '{title}' deleted.")
    return redirect("documents:list")
