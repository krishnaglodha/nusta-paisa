from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.billing.views import public_invoice_pdf_view, public_invoice_view
from apps.mcp_server import views as mcp_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i/<uuid:pk>/", public_invoice_view, name="public_invoice"),
    path("i/<uuid:pk>/pdf/", public_invoice_pdf_view, name="public_invoice_pdf"),
    # Remote MCP Streamable HTTP (both slashless & trailing-slash to prevent 301 on POST)
    path("api/mcp", mcp_views.mcp_endpoint, name="api_mcp_noslash"),
    path("api/mcp/", mcp_views.mcp_endpoint, name="api_mcp"),
    path("mcp", mcp_views.mcp_endpoint, name="mcp_noslash"),
    path("mcp/", include("apps.mcp_server.urls")),
    # OAuth 2.1 Discovery metadata (RFC 9728 / RFC 8414 / OpenID Connect)
    path(
        ".well-known/oauth-protected-resource",
        mcp_views.oauth_protected_resource_view,
        {"resource_path": "/api/mcp"},
        name="well_known_protected_resource",
    ),
    path(
        ".well-known/oauth-protected-resource/",
        mcp_views.oauth_protected_resource_view,
        {"resource_path": "/api/mcp/"},
    ),
    path(
        ".well-known/oauth-protected-resource/api/mcp",
        mcp_views.oauth_protected_resource_view,
        {"resource_path": "/api/mcp"},
    ),
    path(
        ".well-known/oauth-protected-resource/api/mcp/",
        mcp_views.oauth_protected_resource_view,
        {"resource_path": "/api/mcp/"},
    ),
    path(
        ".well-known/oauth-protected-resource/mcp",
        mcp_views.oauth_protected_resource_view,
        {"resource_path": "/mcp"},
    ),
    path(
        ".well-known/oauth-protected-resource/mcp/",
        mcp_views.oauth_protected_resource_view,
        {"resource_path": "/mcp/"},
    ),
    path(
        ".well-known/oauth-authorization-server",
        mcp_views.oauth_authorization_server_view,
        name="well_known_oauth_as",
    ),
    path(".well-known/oauth-authorization-server/", mcp_views.oauth_authorization_server_view),
    path(".well-known/oauth-authorization-server/api/mcp", mcp_views.oauth_authorization_server_view),
    path(".well-known/oauth-authorization-server/api/mcp/", mcp_views.oauth_authorization_server_view),
    path(".well-known/oauth-authorization-server/mcp", mcp_views.oauth_authorization_server_view),
    path(".well-known/oauth-authorization-server/mcp/", mcp_views.oauth_authorization_server_view),
    path(".well-known/openid-configuration", mcp_views.oauth_authorization_server_view, name="well_known_openid"),
    path(".well-known/openid-configuration/", mcp_views.oauth_authorization_server_view),
    # OAuth 2.1 + PKCE endpoints (both slashless & trailing-slash)
    path("api/oauth/register", mcp_views.oauth_register_view, name="oauth_register_noslash"),
    path("api/oauth/register/", mcp_views.oauth_register_view, name="oauth_register"),
    path("api/oauth/authorize", mcp_views.oauth_authorize_view, name="oauth_authorize_noslash"),
    path("api/oauth/authorize/", mcp_views.oauth_authorize_view, name="oauth_authorize"),
    path("api/oauth/token", mcp_views.oauth_token_view, name="oauth_token_noslash"),
    path("api/oauth/token/", mcp_views.oauth_token_view, name="oauth_token"),
    # App routes
    path("accounts/", include("apps.accounts.urls")),
    path("clients/", include("apps.clients.urls")),
    path("billing/", include("apps.billing.urls")),
    path("vendors/", include("apps.vendors.urls")),
    path("checklist/", include("apps.checklist.urls")),
    path("documents/", include("apps.documents.urls")),
    path("reports/", include("apps.reports.urls")),
    path("dashboards/", include("apps.dashboards.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("", include("apps.core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
