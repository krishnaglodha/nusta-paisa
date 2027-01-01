from datetime import date, timedelta
from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory

from apps.accounts.forms import INPUT_CLASS
from apps.billing.models import (
    Invoice,
    InvoiceItem,
    InvoicePayment,
    ProformaInvoice,
    ProformaInvoiceItem,
    Quotation,
    QuotationItem,
    RecurringInvoiceSchedule,
)
from apps.clients.models import Client
from apps.core.models import CompanyBankAccount, Currency


def _common_doc_widgets():
    return {
        "client": forms.Select(attrs={"class": INPUT_CLASS, "data-role": "client-select"}),
        "currency": forms.Select(attrs={"class": INPUT_CLASS, "data-role": "currency-select"}),
        "bank_account": forms.Select(attrs={"class": INPUT_CLASS}),
        "exchange_rate_to_inr": forms.NumberInput(
            attrs={"class": INPUT_CLASS, "step": "0.000001", "data-role": "fx-rate"}
        ),
        "issue_date": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
        "discount_amount": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01", "data-role": "discount"}),
        "notes": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 2}),
        "terms": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 2}),
    }


def _line_item_widgets():
    return {
        "description": forms.Textarea(
            attrs={
                "class": INPUT_CLASS + " rt-source",
                "rows": 2,
                "placeholder": "Service / deliverable description (rich text supported)",
            }
        ),
        "hsn_sac": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "998314"}),
        "quantity": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01", "data-col": "qty"}),
        "unit": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Month / Hrs / Nos"}),
        "unit_price": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01", "data-col": "price"}),
        "gst_rate": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01", "data-col": "gst"}),
    }


class QuotationForm(forms.ModelForm):
    class Meta:
        model = Quotation
        fields = [
            "client",
            "currency",
            "exchange_rate_to_inr",
            "bank_account",
            "issue_date",
            "valid_until",
            "status",
            "discount_amount",
            "notes",
            "terms",
        ]
        widgets = {
            **_common_doc_widgets(),
            "valid_until": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "status": forms.Select(attrs={"class": INPUT_CLASS}),
        }

    def __init__(self, *args, client_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = client_qs if client_qs is not None else Client.objects.filter(is_active=True)
        self.fields["currency"].queryset = Currency.objects.filter(is_active=True)
        self.fields["bank_account"].queryset = CompanyBankAccount.objects.filter(is_active=True)
        self.fields["bank_account"].empty_label = "Default Company Bank Account"
        if not self.instance.pk:
            self.initial.setdefault("issue_date", date.today())
            self.initial.setdefault("valid_until", date.today() + timedelta(days=30))


class ProformaInvoiceForm(forms.ModelForm):
    class Meta:
        model = ProformaInvoice
        fields = [
            "client",
            "currency",
            "exchange_rate_to_inr",
            "bank_account",
            "issue_date",
            "due_date",
            "status",
            "discount_amount",
            "notes",
            "terms",
        ]
        widgets = {
            **_common_doc_widgets(),
            "due_date": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "status": forms.Select(attrs={"class": INPUT_CLASS}),
        }

    def __init__(self, *args, client_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = client_qs if client_qs is not None else Client.objects.filter(is_active=True)
        self.fields["currency"].queryset = Currency.objects.filter(is_active=True)
        self.fields["bank_account"].queryset = CompanyBankAccount.objects.filter(is_active=True)
        self.fields["bank_account"].empty_label = "Default Company Bank Account"
        if not self.instance.pk:
            self.initial.setdefault("issue_date", date.today())
            self.initial.setdefault("due_date", date.today() + timedelta(days=30))


class InvoiceForm(forms.ModelForm):
    # Inline recurring configuration right on the invoice create/edit form
    make_recurring = forms.BooleanField(required=False, label="Make this a recurring invoice")
    rec_frequency = forms.ChoiceField(
        required=False,
        choices=RecurringInvoiceSchedule.Frequency.choices,
        initial=RecurringInvoiceSchedule.Frequency.MONTHLY,
        widget=forms.Select(attrs={"class": INPUT_CLASS}),
        label="Frequency",
    )
    rec_interval_days = forms.IntegerField(
        required=False,
        min_value=1,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. 45"}),
        label="Custom Interval (Days)",
    )
    rec_next_run_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
        label="First / Next Auto-Generation Date",
    )
    rec_end_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
        label="End Date (optional)",
    )
    rec_max_occurrences = forms.IntegerField(
        required=False,
        min_value=1,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "placeholder": "Leave blank for indefinite"}),
        label="Max Occurrences (optional)",
    )
    rec_delivery_mode = forms.ChoiceField(
        required=False,
        choices=RecurringInvoiceSchedule.DeliveryMode.choices,
        initial=RecurringInvoiceSchedule.DeliveryMode.DRAFT,
        widget=forms.Select(attrs={"class": INPUT_CLASS}),
        label="Action on Trigger",
    )
    rec_refresh_fx_rate = forms.BooleanField(
        required=False,
        initial=True,
        label="Refresh exchange rate automatically on each generated invoice",
    )

    class Meta:
        model = Invoice
        fields = [
            "client",
            "currency",
            "exchange_rate_to_inr",
            "bank_account",
            "issue_date",
            "due_date",
            "status",
            "tds_rate",
            "discount_amount",
            "notes",
            "terms",
        ]
        widgets = {
            **_common_doc_widgets(),
            "due_date": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "status": forms.Select(attrs={"class": INPUT_CLASS}),
            "tds_rate": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01", "data-role": "tds-rate"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = Client.objects.filter(is_active=True)
        self.fields["currency"].queryset = Currency.objects.filter(is_active=True)
        self.fields["bank_account"].queryset = CompanyBankAccount.objects.filter(is_active=True)
        self.fields["bank_account"].empty_label = "Default Company Bank Account"
        if not self.instance.pk:
            self.initial.setdefault("issue_date", date.today())
            self.initial.setdefault("due_date", date.today() + timedelta(days=30))
            self.initial.setdefault("rec_next_run_date", date.today() + timedelta(days=30))
        elif hasattr(self.instance, "recurring_schedule"):
            sched = self.instance.recurring_schedule
            self.initial.update(
                {
                    "make_recurring": sched.status != RecurringInvoiceSchedule.Status.CANCELLED,
                    "rec_frequency": sched.frequency,
                    "rec_interval_days": sched.interval_days,
                    "rec_next_run_date": sched.next_run_date,
                    "rec_end_date": sched.end_date,
                    "rec_max_occurrences": sched.max_occurrences,
                    "rec_delivery_mode": sched.delivery_mode,
                    "rec_refresh_fx_rate": sched.refresh_fx_rate,
                }
            )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("make_recurring"):
            if not cleaned.get("rec_next_run_date"):
                self.add_error("rec_next_run_date", "Select the next generation date for recurring invoices.")
            if cleaned.get("rec_frequency") == RecurringInvoiceSchedule.Frequency.CUSTOM_DAYS and not cleaned.get(
                "rec_interval_days"
            ):
                self.add_error("rec_interval_days", "Enter interval days for custom frequency.")
        return cleaned


class InvoicePaymentForm(forms.ModelForm):
    class Meta:
        model = InvoicePayment
        fields = ["payment_date", "amount_received", "tds_deducted", "payment_mode", "reference_number", "notes"]
        widgets = {
            "payment_date": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "amount_received": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "tds_deducted": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01"}),
            "payment_mode": forms.Select(attrs={"class": INPUT_CLASS}),
            "reference_number": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "UTR / NEFT / SWIFT Ref"}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 2}),
        }

    def __init__(self, *args, invoice: Invoice | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("payment_date", date.today())
        if invoice and not self.instance.pk:
            suggested_tds = max(Decimal("0.00"), invoice.tds_amount - invoice.tds_deducted)
            suggested_cash = max(Decimal("0.00"), invoice.balance_due - suggested_tds)
            self.initial.setdefault("tds_deducted", suggested_tds)
            self.initial.setdefault("amount_received", suggested_cash)


class RecurringScheduleUpdateForm(forms.ModelForm):
    class Meta:
        model = RecurringInvoiceSchedule
        fields = [
            "frequency",
            "interval_days",
            "next_run_date",
            "end_date",
            "max_occurrences",
            "delivery_mode",
            "refresh_fx_rate",
            "payment_terms_days",
            "status",
        ]
        widgets = {
            "frequency": forms.Select(attrs={"class": INPUT_CLASS}),
            "interval_days": forms.NumberInput(attrs={"class": INPUT_CLASS}),
            "next_run_date": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "end_date": forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}),
            "max_occurrences": forms.NumberInput(attrs={"class": INPUT_CLASS}),
            "delivery_mode": forms.Select(attrs={"class": INPUT_CLASS}),
            "payment_terms_days": forms.NumberInput(attrs={"class": INPUT_CLASS}),
            "status": forms.Select(attrs={"class": INPUT_CLASS}),
        }


class SendEmailForm(forms.Form):
    to_email = forms.EmailField(widget=forms.EmailInput(attrs={"class": INPUT_CLASS}))
    cc_emails = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Comma-separated CC emails"}),
    )
    subject = forms.CharField(widget=forms.TextInput(attrs={"class": INPUT_CLASS}))
    body = forms.CharField(widget=forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 5}))


QuotationItemFormSet = inlineformset_factory(
    Quotation,
    QuotationItem,
    fields=["description", "hsn_sac", "quantity", "unit", "unit_price", "gst_rate"],
    extra=1,
    can_delete=True,
    widgets=_line_item_widgets(),
)

ProformaItemFormSet = inlineformset_factory(
    ProformaInvoice,
    ProformaInvoiceItem,
    fields=["description", "hsn_sac", "quantity", "unit", "unit_price", "gst_rate"],
    extra=1,
    can_delete=True,
    widgets=_line_item_widgets(),
)

InvoiceItemFormSet = inlineformset_factory(
    Invoice,
    InvoiceItem,
    fields=["description", "hsn_sac", "quantity", "unit", "unit_price", "gst_rate"],
    extra=1,
    can_delete=True,
    widgets=_line_item_widgets(),
)
