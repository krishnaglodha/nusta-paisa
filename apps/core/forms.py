from django import forms

from apps.accounts.forms import INPUT_CLASS

from .models import CompanyBankAccount, CompanySettings, Currency


class CompanySettingsForm(forms.ModelForm):
    class Meta:
        model = CompanySettings
        exclude = ["updated_at"]
        widgets = {
            "company_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "legal_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "signatory_name": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "e.g., Krishna Glodha, Director"}
            ),
            "email": forms.EmailInput(attrs={"class": INPUT_CLASS}),
            "phone": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "website": forms.URLInput(attrs={"class": INPUT_CLASS}),
            "address_line1": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "address_line2": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "city": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "state_code": forms.Select(attrs={"class": INPUT_CLASS}),
            "pincode": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "country": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "gstin": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "27AABCN1234F1Z5"}),
            "pan": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "AABCN1234F"}),
            "cin": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "lut_number": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "lut_valid_until": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "primary_color": forms.TextInput(
                attrs={
                    "class": "h-10 w-14 rounded-lg border border-slate-300 bg-white p-1 cursor-pointer",
                    "type": "color",
                }
            ),
            "secondary_color": forms.TextInput(
                attrs={
                    "class": "h-10 w-14 rounded-lg border border-slate-300 bg-white p-1 cursor-pointer",
                    "type": "color",
                }
            ),
            "invoice_footer_note": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 2}),
            "bottom_marketing": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS + " rt-settings-source",
                    "rows": 4,
                    "placeholder": "e.g., Check out our new GIS & Cloud retainer packages...",
                }
            ),
            "default_terms": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 3}),
            "default_payment_terms_days": forms.NumberInput(attrs={"class": INPUT_CLASS}),
            "default_gst_rate": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "default_sac_code": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "quotation_prefix": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "proforma_prefix": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "invoice_prefix": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "bank_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "account_holder_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "account_number": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "ifsc_code": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "branch": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "swift_code": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "upi_id": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "brevo_sender_email": forms.EmailInput(
                attrs={"class": INPUT_CLASS, "placeholder": "billing@yourdomain.com"}
            ),
            "brevo_sender_name": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "Rotten Grapes Private Limited"}
            ),
            "remind_days_before_due": forms.NumberInput(attrs={"class": INPUT_CLASS}),
            "remind_days_after_due": forms.TextInput(attrs={"class": INPUT_CLASS}),
        }


class CompanyBankAccountForm(forms.ModelForm):
    class Meta:
        model = CompanyBankAccount
        fields = [
            "label",
            "bank_name",
            "account_holder_name",
            "account_number",
            "ifsc_code",
            "branch",
            "swift_code",
            "iban",
            "upi_id",
            "currency",
            "is_default",
            "is_active",
        ]
        widgets = {
            "label": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g., HDFC Current (INR)"}),
            "bank_name": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "HDFC Bank Ltd."}),
            "account_holder_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "account_number": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "ifsc_code": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "HDFC0000123"}),
            "branch": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "swift_code": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "HDFCINBB"}),
            "iban": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Optional (EUR/GBP wires)"}),
            "upi_id": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "company@bank"}),
            "currency": forms.Select(attrs={"class": INPUT_CLASS}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["currency"].queryset = Currency.objects.filter(is_active=True)
        self.fields["currency"].empty_label = "All / Any Currency"


class CurrencyForm(forms.ModelForm):
    class Meta:
        model = Currency
        fields = ["code", "name", "symbol", "fallback_rate_to_inr", "is_active"]
        widgets = {
            "code": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "JPY"}),
            "name": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Japanese Yen"}),
            "symbol": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "¥"}),
            "fallback_rate_to_inr": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.000001"}),
        }
