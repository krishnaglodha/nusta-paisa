from django.urls import path

from . import views

app_name = "dashboards"

urlpatterns = [
    path("", views.dashboard_list_view, name="list"),
    path("new/", views.dashboard_create_view, name="create"),
    path("<int:pk>/", views.dashboard_detail_view, name="detail"),
    path("<int:pk>/edit/", views.dashboard_edit_view, name="edit"),
    path("<int:pk>/delete/", views.dashboard_delete_view, name="delete"),
    path("<int:dash_pk>/widgets/new/", views.widget_form_view, name="widget_create"),
    path("<int:dash_pk>/widgets/<int:pk>/edit/", views.widget_form_view, name="widget_edit"),
    path("<int:dash_pk>/widgets/<int:pk>/delete/", views.widget_delete_view, name="widget_delete"),
    path("<int:dash_pk>/widgets/<int:pk>/move/<str:direction>/", views.widget_move_view, name="widget_move"),
    path("<int:dash_pk>/widgets/<int:pk>/export-csv/", views.widget_export_csv_view, name="widget_export_csv"),
]
