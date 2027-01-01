from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import redirect, render

from apps.accounts.permissions import permission_required

from .models import EmailLog
from .tasks import send_test_email_task


@permission_required("emails.view")
def email_log_list_view(request):
    qs = EmailLog.objects.select_related("sent_by")
    if request.user.is_sales:
        qs = qs.filter(sent_by=request.user)
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "notifications/email_logs.html", {"page_obj": page_obj})


@permission_required("settings.write")
def test_brevo_view(request):
    if request.method == "POST":
        to_email = request.POST.get("test_email", "").strip()
        if to_email:
            send_test_email_task.delay(to_email, request.user.pk)
            messages.success(request, f"Brevo test email queued to {to_email}. Check Email Logs shortly.")
        else:
            messages.error(request, "Enter a recipient email address.")
    return redirect("/settings/?tab=email")
