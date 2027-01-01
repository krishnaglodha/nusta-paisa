from django.urls import path

from . import views

app_name = "documents"

urlpatterns = [
    path("", views.document_list_view, name="list"),
    path("new/", views.document_form_view, name="create"),
    path("<int:pk>/edit/", views.document_form_view, name="edit"),
    path("<int:pk>/download/", views.document_download_view, name="download"),
    path("<int:pk>/delete/", views.document_delete_view, name="delete"),
]
