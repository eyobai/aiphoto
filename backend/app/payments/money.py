"""Money as whole minor units (santim for ETB): never floating point."""

import re

_DECIMAL = re.compile(r"^(\d{1,15})(?:\.(\d+))?$")


def decimal_to_minor(value: object, minor_units: int = 2) -> int | None:
    """`400`, `"400.00"`, `"12.5"` -> minor units. None if it is not a plain non-negative decimal, or has more
    non-zero decimals than the currency allows."""
    if isinstance(value, bool):
        return None
    text = str(value).strip() if isinstance(value, int | float | str) else ""
    m = _DECIMAL.match(text)
    if not m:
        return None
    fraction = m.group(2) or ""
    if len(fraction) > minor_units and re.search(r"[1-9]", fraction[minor_units:]):
        return None
    return int(m.group(1) + fraction[:minor_units].ljust(minor_units, "0"))


def minor_to_decimal(amount_minor: int, minor_units: int = 2) -> str:
    """12550 -> "125.50" (the text form Chapa expects)."""
    if minor_units == 0:
        return str(amount_minor)
    digits = str(amount_minor).rjust(minor_units + 1, "0")
    return f"{digits[:-minor_units]}.{digits[-minor_units:]}"


def format_etb(amount_minor: int) -> str:
    """For people: 150000 -> "1,500 ብር" style is done in the clients; this is "1,500.00"."""
    whole, cents = divmod(amount_minor, 100)
    return f"{whole:,}.{cents:02d}"
