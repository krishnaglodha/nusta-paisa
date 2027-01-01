from decimal import Decimal


def format_indian_number(value) -> str:
    """Format Decimal/float in Indian digit grouping (e.g., 12,34,567.89)."""
    try:
        num = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    except Exception:
        return "0.00"
    neg = num < 0
    num = abs(num)
    int_part, frac_part = f"{num:.2f}".split(".")
    if len(int_part) > 3:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        int_part = ",".join(groups) + "," + last3
    return f"{'-' if neg else ''}{int_part}.{frac_part}"


def number_to_words(value, currency_code: str = "INR") -> str:
    """Convert amount to words using Indian system for INR and Western for others."""
    ones = [
        "",
        "One",
        "Two",
        "Three",
        "Four",
        "Five",
        "Six",
        "Seven",
        "Eight",
        "Nine",
        "Ten",
        "Eleven",
        "Twelve",
        "Thirteen",
        "Fourteen",
        "Fifteen",
        "Sixteen",
        "Seventeen",
        "Eighteen",
        "Nineteen",
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def _two(n: int) -> str:
        if n < 20:
            return ones[n]
        return (tens[n // 10] + (" " + ones[n % 10] if n % 10 else "")).strip()

    def _three(n: int) -> str:
        h, rem = divmod(n, 100)
        parts = []
        if h:
            parts.append(f"{ones[h]} Hundred")
        if rem:
            parts.append(_two(rem))
        return " ".join(parts)

    def _indian(n: int) -> str:
        if n == 0:
            return "Zero"
        crore, n = divmod(n, 10000000)
        lakh, n = divmod(n, 100000)
        thousand, rem = divmod(n, 1000)
        parts = []
        if crore:
            parts.append(f"{_indian(crore)} Crore")
        if lakh:
            parts.append(f"{_two(lakh)} Lakh")
        if thousand:
            parts.append(f"{_two(thousand)} Thousand")
        if rem:
            parts.append(_three(rem))
        return " ".join(parts)

    def _western(n: int) -> str:
        if n == 0:
            return "Zero"
        billion, n = divmod(n, 1000000000)
        million, n = divmod(n, 1000000)
        thousand, rem = divmod(n, 1000)
        parts = []
        if billion:
            parts.append(f"{_three(billion)} Billion")
        if million:
            parts.append(f"{_three(million)} Million")
        if thousand:
            parts.append(f"{_three(thousand)} Thousand")
        if rem:
            parts.append(_three(rem))
        return " ".join(parts)

    num = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    whole = int(abs(num))
    fraction = int((abs(num) - whole) * 100)
    code = (currency_code or "INR").upper()
    major_map = {
        "INR": ("Rupees", "Paise"),
        "USD": ("US Dollars", "Cents"),
        "EUR": ("Euros", "Cents"),
        "GBP": ("British Pounds", "Pence"),
        "SGD": ("Singapore Dollars", "Cents"),
        "AED": ("UAE Dirhams", "Fils"),
        "AUD": ("Australian Dollars", "Cents"),
        "CAD": ("Canadian Dollars", "Cents"),
    }
    major, minor = major_map.get(code, (code, "Cents"))
    words = _indian(whole) if code == "INR" else _western(whole)
    if fraction:
        return f"{major} {words} and {_two(fraction)} {minor} Only"
    return f"{major} {words} Only"
