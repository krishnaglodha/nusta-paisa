from decimal import ROUND_HALF_UP, Decimal

import requests
from django.conf import settings
from django.db import transaction

from apps.core.models import Currency, ExchangeRate


class ExchangeRateError(Exception):
    pass


def _quantize_rate(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def fetch_and_store_rates(timeout: int = 15) -> dict:
    """
    Single API call to ExchangeRate-API v6:
        GET {EXCHANGE_RATE_API_BASE_URL}/{EXCHANGE_RATE_API_KEY}/latest/{BASE_CURRENCY}
    Default base currency is USD. Computes rate_to_inr = rates['INR'] / rates[code]
    for every active Currency and persists ExchangeRate snapshots atomically.
    """
    api_key = getattr(settings, "EXCHANGE_RATE_API_KEY", "").strip()
    base_url = getattr(settings, "EXCHANGE_RATE_API_BASE_URL", "https://v6.exchangerate-api.com/v6").rstrip("/")
    base_currency = getattr(settings, "EXCHANGE_RATE_BASE_CURRENCY", "USD").upper()

    if not api_key:
        raise ExchangeRateError("EXCHANGE_RATE_API_KEY is not configured in environment variables.")

    url = f"{base_url}/{api_key}/latest/{base_currency}"
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        raise ExchangeRateError(f"Failed to reach ExchangeRate-API: {exc}") from exc
    except ValueError as exc:
        raise ExchangeRateError("Invalid JSON response from ExchangeRate-API.") from exc

    if payload.get("result") != "success":
        err_type = payload.get("error-type", "unknown-error")
        raise ExchangeRateError(f"ExchangeRate-API returned error: {err_type}")

    rates = payload.get("conversion_rates") or {}
    if "INR" not in rates:
        raise ExchangeRateError("Response from ExchangeRate-API did not include INR rate.")

    api_updated_at = payload.get("time_last_update_utc", "")
    base_to_inr = Decimal(str(rates["INR"]))
    active_currencies = list(Currency.objects.filter(is_active=True))

    updated = []
    skipped = []
    with transaction.atomic():
        for currency in active_currencies:
            code = currency.code.upper()
            if code == "INR":
                rate_from_base = Decimal(str(rates["INR"]))
                rate_to_inr = Decimal("1.000000")
            elif code == base_currency:
                rate_from_base = Decimal("1.000000")
                rate_to_inr = _quantize_rate(base_to_inr)
            elif code in rates:
                raw_from_base = Decimal(str(rates[code]))
                if raw_from_base <= 0:
                    skipped.append(code)
                    continue
                rate_from_base = _quantize_rate(raw_from_base)
                rate_to_inr = _quantize_rate(base_to_inr / raw_from_base)
            else:
                skipped.append(code)
                continue

            ExchangeRate.objects.create(
                currency=currency,
                base_currency=base_currency,
                rate_from_base=rate_from_base,
                rate_to_inr=rate_to_inr,
                source="exchangerate-api",
                api_updated_at=api_updated_at,
            )
            currency.fallback_rate_to_inr = rate_to_inr
            currency.save(update_fields=["fallback_rate_to_inr"])
            updated.append({"code": code, "rate_to_inr": str(rate_to_inr)})

    return {
        "base_currency": base_currency,
        "api_updated_at": api_updated_at,
        "updated": updated,
        "skipped": skipped,
    }


def get_latest_rate_to_inr(currency_code: str) -> Decimal:
    code = (currency_code or "INR").upper()
    if code == "INR":
        return Decimal("1.000000")
    currency = Currency.objects.filter(code=code).first()
    if not currency:
        return Decimal("1.000000")
    return currency.latest_rate_to_inr
