from django.contrib import admin

from .models import CustomDashboard, DashboardWidget


class WidgetInline(admin.TabularInline):
    model = DashboardWidget
    extra = 0


@admin.register(CustomDashboard)
class CustomDashboardAdmin(admin.ModelAdmin):
    list_display = ["name", "created_by", "updated_at"]
    inlines = [WidgetInline]
