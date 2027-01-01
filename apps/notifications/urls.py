from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("logs/", views.email_log_list_view, name="logs"),
    path("test-brevo/", views.test_brevo_view, name="test_brevo"),
]
