from django import template

from apps.core.services.formatting import format_indian_number, number_to_words
from apps.core.services.richtext import render_rich_text

register = template.Library()


@register.filter
def inr(value):
    return f"₹{format_indian_number(value)}"


@register.filter
def money(value, symbol="₹"):
    return f"{symbol}{format_indian_number(value)}"


@register.filter
def amount_words(value, currency_code="INR"):
    return number_to_words(value, currency_code)


@register.filter
def rich_text(value):
    return render_rich_text(value)


@register.filter
def get_item(mapping, key):
    if isinstance(mapping, dict):
        return mapping.get(key)
    return None
