from django import forms

from apps.accounts.forms import INPUT_CLASS
from apps.accounts.permissions import scope_queryset
from apps.clients.models import Client
from apps.core.models import Currency
from apps.vendors.models import Vendor

from .models import CustomDashboard, DashboardWidget
from .services import allowed_data_sources_for_user

STATUS_CHOICES = [
    ("DRAFT", "Draft"),
    ("SENT", "Sent"),
    ("ACCEPTED", "Accepted"),
    ("REJECTED", "Rejected"),
    ("CONVERTED", "Converted"),
    ("PARTIALLY_PAID", "Partially Paid"),
    ("PAID", "Paid"),
    ("OVERDUE", "Overdue"),
    ("PENDING", "Pending (Vendor)"),
    ("CANCELLED", "Cancelled"),
]


class CustomDashboardForm(forms.ModelForm):
    class Meta:
        model = CustomDashboard
        fields = ["name", "description", "default_date_from", "default_date_to"]
        widgets = {
            "name": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "e.g., Satpalda P&L or International Sales"}
            ),
            "description": forms.Textarea(
                attrs={"class": INPUT_CLASS, "rows": 2, "placeholder": "Optional notes about this dashboard"}
            ),
            "default_date_from": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "default_date_to": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
        }


class DashboardWidgetForm(forms.ModelForm):
    statuses = forms.MultipleChoiceField(
        required=False,
        choices=STATUS_CHOICES,
        widget=forms.SelectMultiple(attrs={"class": INPUT_CLASS}),
        label="Statuses (optional)",
    )

    class Meta:
        model = DashboardWidget
        fields = [
            "title",
            "widget_type",
            "data_source",
            "metric",
            "group_by",
            "width",
            "currency_mode",
            "currencies",
            "clients",
            "vendors",
            "statuses",
            "date_from",
            "date_to",
            "row_limit",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g., Monthly Invoices Sent"}),
            "widget_type": forms.Select(attrs={"class": INPUT_CLASS}),
            "data_source": forms.Select(attrs={"class": INPUT_CLASS}),
            "metric": forms.Select(attrs={"class": INPUT_CLASS}),
            "group_by": forms.Select(attrs={"class": INPUT_CLASS}),
            "width": forms.Select(attrs={"class": INPUT_CLASS}),
            "currency_mode": forms.Select(attrs={"class": INPUT_CLASS}),
            "currencies": forms.SelectMultiple(attrs={"class": INPUT_CLASS}),
            "clients": forms.SelectMultiple(attrs={"class": INPUT_CLASS}),
            "vendors": forms.SelectMultiple(attrs={"class": INPUT_CLASS}),
            "date_from": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "date_to": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "row_limit": forms.NumberInput(attrs={"class": INPUT_CLASS, "min": 1, "max": 200}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        allowed_sources = allowed_data_sources_for_user(user)
        self.fields["data_source"].choices = allowed_sources
        self.fields["currencies"].queryset = Currency.objects.all().order_by("code")
        self.fields["clients"].queryset = (
            scope_queryset(user, Client.objects.all()).order_by("name") if user else Client.objects.none()
        )
        self.fields["vendors"].queryset = Vendor.objects.all().order_by("name")
