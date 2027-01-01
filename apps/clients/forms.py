from django import forms

from apps.accounts.forms import INPUT_CLASS
from apps.core.models import CompanyBankAccount, Currency

from .models import Client


class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        exclude = ["created_by", "created_at", "updated_at"]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "company_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "contact_person": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "email": forms.EmailInput(attrs={"class": INPUT_CLASS}),
            "cc_emails": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "cfo@client.com, ap@client.com"}),
            "phone": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "address_line1": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "address_line2": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "city": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "state_code": forms.Select(attrs={"class": INPUT_CLASS}),
            "pincode": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "country": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "currency": forms.Select(attrs={"class": INPUT_CLASS}),
            "default_bank_account": forms.Select(attrs={"class": INPUT_CLASS}),
            "gst_treatment": forms.Select(attrs={"class": INPUT_CLASS}),
            "gstin": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "27AAECS4567D1Z2"}),
            "pan": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "AAECS4567D"}),
            "default_tds_rate": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "payment_terms_days": forms.NumberInput(
                attrs={"class": INPUT_CLASS, "placeholder": "Defaults to company setting"}
            ),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["currency"].queryset = Currency.objects.filter(is_active=True)
        self.fields["default_bank_account"].queryset = CompanyBankAccount.objects.filter(is_active=True)
        self.fields["default_bank_account"].empty_label = "Use Company Default Bank Account"
