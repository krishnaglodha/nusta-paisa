from datetime import date

from django import forms

from apps.accounts.forms import INPUT_CLASS
from apps.clients.models import Client
from apps.core.models import Currency

from .models import Vendor, VendorPayment


class VendorForm(forms.ModelForm):
    class Meta:
        model = Vendor
        exclude = ["created_by", "created_at", "updated_at"]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "company_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "contact_person": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "email": forms.EmailInput(attrs={"class": INPUT_CLASS}),
            "phone": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "address": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 2}),
            "state_code": forms.Select(attrs={"class": INPUT_CLASS}),
            "gstin": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "pan": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "category": forms.Select(attrs={"class": INPUT_CLASS}),
            "default_tds_section": forms.Select(attrs={"class": INPUT_CLASS}),
            "default_tds_rate": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "bank_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "account_number": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "ifsc_code": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "upi_id": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 2}),
        }


class VendorPaymentForm(forms.ModelForm):
    class Meta:
        model = VendorPayment
        exclude = [
            "total_bill_amount",
            "total_bill_inr",
            "tds_amount",
            "net_payable",
            "created_by",
            "created_at",
            "updated_at",
        ]
        widgets = {
            "vendor": forms.Select(attrs={"class": INPUT_CLASS}),
            "client": forms.Select(attrs={"class": INPUT_CLASS}),
            "bill_number": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "bill_date": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "payment_date": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "currency": forms.Select(attrs={"class": INPUT_CLASS}),
            "exchange_rate_to_inr": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.000001"}),
            "taxable_amount": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "cgst_amount": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "sgst_amount": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "igst_amount": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "tds_section": forms.Select(attrs={"class": INPUT_CLASS}),
            "tds_rate": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "amount_paid": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "status": forms.Select(attrs={"class": INPUT_CLASS}),
            "payment_mode": forms.Select(attrs={"class": INPUT_CLASS}),
            "reference_number": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vendor"].queryset = Vendor.objects.filter(is_active=True)
        self.fields["client"].queryset = Client.objects.all().order_by("name")
        self.fields["client"].empty_label = "— Optional Client Tag —"
        self.fields["currency"].queryset = Currency.objects.filter(is_active=True)
        if not self.instance.pk:
            self.initial.setdefault("bill_date", date.today())
            inr = Currency.objects.filter(code="INR").first()
            if inr:
                self.initial.setdefault("currency", inr)
