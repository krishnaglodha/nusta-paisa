from django.urls import path

from . import views

app_name = "checklist"

urlpatterns = [
    path("", views.checklist_list_view, name="list"),
    path("sync/", views.checklist_sync_view, name="sync"),
    path("export/csv/", views.checklist_export_csv_view, name="export_csv"),
    path("<int:pk>/update/", views.checklist_update_view, name="update"),
]
