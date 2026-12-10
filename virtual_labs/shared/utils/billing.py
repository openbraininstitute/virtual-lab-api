from datetime import datetime, timezone


def amount_to_float(amount: int) -> float:
    return amount // 100 + amount % 100 / 100


def amount_to_cent(number: float) -> int:
    """Converts a dollar amount to cents"""

    return int(number * 100)


def invoice_months(start: datetime, end: datetime) -> int:
    """Monthly invoices from start's month through end's month, in UTC."""
    a, b = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    return (b.year - a.year) * 12 + b.month - a.month + 1
