from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.billing.views import public_invoice_pdf_view, public_invoice_view

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i/<uuid:pk>/", public_invoice_view, name="public_invoice"),
    path("i/<uuid:pk>/pdf/", public_invoice_pdf_view, name="public_invoice_pdf"),
    path("accounts/", include("apps.accounts.urls")),
    path("clients/", include("apps.clients.urls")),
    path("billing/", include("apps.billing.urls")),
    path("vendors/", include("apps.vendors.urls")),
    path("checklist/", include("apps.checklist.urls")),
    path("documents/", include("apps.documents.urls")),
    path("reports/", include("apps.reports.urls")),
    path("dashboards/", include("apps.dashboards.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("mcp/", include("apps.mcp_server.urls")),
    path("", include("apps.core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
