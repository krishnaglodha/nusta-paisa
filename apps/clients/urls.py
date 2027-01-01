from django.urls import path

from . import views

app_name = "clients"

urlpatterns = [
    path("", views.client_list_view, name="list"),
    path("new/", views.client_create_view, name="create"),
    path("<int:pk>/", views.client_detail_view, name="detail"),
    path("<int:pk>/edit/", views.client_edit_view, name="edit"),
    path("<int:pk>/archive/", views.client_archive_view, name="archive"),
    path("<int:pk>/unarchive/", views.client_unarchive_view, name="unarchive"),
    path("<int:pk>/delete/", views.client_delete_view, name="delete"),
]
