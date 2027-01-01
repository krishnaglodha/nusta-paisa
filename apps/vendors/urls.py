from django.urls import path

from . import views

app_name = "vendors"

urlpatterns = [
    path("", views.vendor_list_view, name="vendor_list"),
    path("new/", views.vendor_form_view, name="vendor_create"),
    path("<int:pk>/edit/", views.vendor_form_view, name="vendor_edit"),
    path("<int:pk>/delete/", views.vendor_delete_view, name="vendor_delete"),
    path("payments/", views.payment_list_view, name="payment_list"),
    path("payments/new/", views.payment_form_view, name="payment_create"),
    path("payments/<int:pk>/edit/", views.payment_form_view, name="payment_edit"),
    path("payments/<int:pk>/delete/", views.payment_delete_view, name="payment_delete"),
]
