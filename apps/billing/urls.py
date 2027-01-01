from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("api/client-meta/<int:client_id>/", views.client_tax_meta_view, name="client_meta"),
    # Quotations
    path("quotations/", views.quotation_list_view, name="quotation_list"),
    path(
        "quotations/bulk-action/", views.doc_bulk_action_view, {"doc_kind": "quotation"}, name="quotation_bulk_action"
    ),
    path("quotations/new/", views.quotation_form_view, name="quotation_create"),
    path("quotations/<int:pk>/", views.quotation_detail_view, name="quotation_detail"),
    path("quotations/<int:pk>/edit/", views.quotation_form_view, name="quotation_edit"),
    path("quotations/<int:pk>/pdf/", views.quotation_pdf_view, name="quotation_pdf"),
    path("quotations/<int:pk>/send/", views.quotation_send_view, name="quotation_send"),
    path("quotations/<int:pk>/delete/", views.quotation_delete_view, name="quotation_delete"),
    path("quotations/<int:pk>/to-proforma/", views.quotation_to_proforma_view, name="quotation_to_proforma"),
    path("quotations/<int:pk>/to-invoice/", views.quotation_to_invoice_view, name="quotation_to_invoice"),
    # Proforma Invoices
    path("proformas/", views.proforma_list_view, name="proforma_list"),
    path("proformas/bulk-action/", views.doc_bulk_action_view, {"doc_kind": "proforma"}, name="proforma_bulk_action"),
    path("proformas/new/", views.proforma_form_view, name="proforma_create"),
    path("proformas/<int:pk>/", views.proforma_detail_view, name="proforma_detail"),
    path("proformas/<int:pk>/edit/", views.proforma_form_view, name="proforma_edit"),
    path("proformas/<int:pk>/pdf/", views.proforma_pdf_view, name="proforma_pdf"),
    path("proformas/<int:pk>/send/", views.proforma_send_view, name="proforma_send"),
    path("proformas/<int:pk>/delete/", views.proforma_delete_view, name="proforma_delete"),
    path("proformas/<int:pk>/to-invoice/", views.proforma_to_invoice_view, name="proforma_to_invoice"),
    # Invoices (UUID primary key)
    path("invoices/", views.invoice_list_view, name="invoice_list"),
    path("invoices/bulk-action/", views.doc_bulk_action_view, {"doc_kind": "invoice"}, name="invoice_bulk_action"),
    path("invoices/new/", views.invoice_form_view, name="invoice_create"),
    path("invoices/<uuid:pk>/", views.invoice_detail_view, name="invoice_detail"),
    path("invoices/<uuid:pk>/edit/", views.invoice_form_view, name="invoice_edit"),
    path("invoices/<uuid:pk>/pdf/", views.invoice_pdf_view, name="invoice_pdf"),
    path("invoices/<uuid:pk>/send/", views.invoice_send_view, name="invoice_send"),
    path("invoices/<uuid:pk>/payments/add/", views.invoice_record_payment_view, name="invoice_payment_add"),
    path("invoices/<uuid:pk>/delete/", views.invoice_delete_view, name="invoice_delete"),
    # Payments Received
    path("payments-received/", views.payments_received_list_view, name="payments_received_list"),
    # Recurring Schedules
    path("recurring/", views.recurring_list_view, name="recurring_list"),
    path("recurring/<int:pk>/edit/", views.recurring_edit_view, name="recurring_edit"),
    path("recurring/<int:pk>/<str:action>/", views.recurring_action_view, name="recurring_action"),
]
