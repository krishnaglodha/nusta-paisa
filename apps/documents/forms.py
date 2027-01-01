from datetime import date

from django import forms

from apps.accounts.forms import INPUT_CLASS

from .models import FinanceDocument


class FinanceDocumentForm(forms.ModelForm):
    class Meta:
        model = FinanceDocument
        fields = [
            "title",
            "category",
            "bank_account_label",
            "statement_month",
            "statement_year",
            "file",
            "description",
        ]
        widgets = {
            "title": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "e.g., HDFC Statement — December 2026"}
            ),
            "category": forms.Select(attrs={"class": INPUT_CLASS}),
            "bank_account_label": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "HDFC Current A/C ****5678"}
            ),
            "statement_month": forms.Select(attrs={"class": INPUT_CLASS}),
            "statement_year": forms.NumberInput(attrs={"class": INPUT_CLASS, "min": 2015, "max": 2100}),
            "description": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            today = date.today()
            self.initial.setdefault("statement_month", today.month)
            self.initial.setdefault("statement_year", today.year)
