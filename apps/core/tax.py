"""Indian GST: states, registration numbers and prices with the tax inside."""

import re
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError

# The first two digits of a GSTIN.
STATES = [
    ("35", "Andaman and Nicobar Islands"),
    ("37", "Andhra Pradesh"),
    ("12", "Arunachal Pradesh"),
    ("18", "Assam"),
    ("10", "Bihar"),
    ("04", "Chandigarh"),
    ("22", "Chhattisgarh"),
    ("26", "Dadra and Nagar Haveli and Daman and Diu"),
    ("07", "Delhi"),
    ("30", "Goa"),
    ("24", "Gujarat"),
    ("06", "Haryana"),
    ("02", "Himachal Pradesh"),
    ("01", "Jammu and Kashmir"),
    ("20", "Jharkhand"),
    ("29", "Karnataka"),
    ("32", "Kerala"),
    ("38", "Ladakh"),
    ("31", "Lakshadweep"),
    ("23", "Madhya Pradesh"),
    ("27", "Maharashtra"),
    ("14", "Manipur"),
    ("17", "Meghalaya"),
    ("15", "Mizoram"),
    ("13", "Nagaland"),
    ("21", "Odisha"),
    ("34", "Puducherry"),
    ("03", "Punjab"),
    ("08", "Rajasthan"),
    ("11", "Sikkim"),
    ("33", "Tamil Nadu"),
    ("36", "Telangana"),
    ("16", "Tripura"),
    ("09", "Uttar Pradesh"),
    ("05", "Uttarakhand"),
    ("19", "West Bengal"),
]
STATE_NAMES = dict(STATES)
# Union territories without a parliament of their own charge UTGST and not SGST.
UNION_TERRITORIES = ("04", "26", "31", "35", "38")

GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_check_digit(first: str) -> str:
    """The last character of a GSTIN, calculated from the 14 before it."""
    total = 0
    for position, character in enumerate(first):
        product = _DIGITS.index(character) * (1 + position % 2)
        total += product // 36 + product % 36
    return _DIGITS[-total % 36]


def validate_gstin(value: str) -> None:
    if not GSTIN.fullmatch(value) or value[:2] not in STATE_NAMES:
        raise ValidationError(
            "A GSTIN has 15 characters and starts with the number of the state, "
            "for example 27AAPFU0939F1ZV."
        )
    if gstin_check_digit(value[:14]) != value[14]:
        raise ValidationError("This GSTIN has a typing mistake. Check each character.")


def whole_rupees(amount) -> Decimal:
    return Decimal(amount).quantize(Decimal(1), rounding=ROUND_HALF_UP)


def price_from_total(total, rate) -> Decimal:
    """The taxable value inside a price that includes rate percent GST."""
    value = Decimal(total) * 100 / (100 + Decimal(rate))
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
