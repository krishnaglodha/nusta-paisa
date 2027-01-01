from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),
    path("settings/", views.settings_view, name="settings"),
    path("settings/bank-accounts/add/", views.bank_account_create_view, name="bank_account_create"),
    path("settings/bank-accounts/<int:pk>/edit/", views.bank_account_edit_view, name="bank_account_edit"),
    path(
        "settings/bank-accounts/<int:pk>/set-default/",
        views.bank_account_set_default_view,
        name="bank_account_set_default",
    ),
    path("settings/bank-accounts/<int:pk>/delete/", views.bank_account_delete_view, name="bank_account_delete"),
    path("currencies/", views.currency_list_view, name="currency_list"),
    path("currencies/refresh/", views.currency_refresh_view, name="currency_refresh"),
]
