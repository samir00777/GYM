from datetime import date, datetime, time, timedelta
from decimal import Decimal
from ipaddress import ip_address, ip_network
from urllib.parse import quote

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.text import slugify

IMAGE_TYPES = {"JPEG", "PNG", "WEBP"}
DOCUMENT_TYPES = {
    ".pdf": b"%PDF",
    ".jpg": b"\xff\xd8",
    ".jpeg": b"\xff\xd8",
    ".png": b"\x89PNG",
}


def generate_unique_slug(model, text: str, field: str = "slug") -> str:
    """Slug for text, with -2, -3... added until no row of model uses it."""
    max_length = model._meta.get_field(field).max_length
    base = slugify(text)[: max_length - 6] or "item"
    slug, number = base, 2
    while model._default_manager.filter(**{field: slug}).exists():
        slug, number = f"{base}-{number}", number + 1
    return slug


def delete_file_later(storage, name: str) -> None:
    """Remove an uploaded file once the change in the database is safe."""
    if name:
        transaction.on_commit(lambda: storage.delete(name))


def send_templated_email(
    subject: str,
    template: str,
    context: dict,
    to: str,
    attachments=(),
    *,
    user=None,
    branch=None,
    dedupe_key=None,
):
    """Send templates/emails/<template>.html with a plain-text copy (<template>.txt).

    The email leaves after the commit. When the mail server refuses it, it stays in the
    outbox: the site tries again and shows it to the staff.
    """
    from apps.notifications.services import queue_message

    from .models import SiteSetting

    context = {"SITE_NAME": SiteSetting.load().gym_name, **context}
    return queue_message(
        "email",
        to,
        subject,
        render_to_string(f"emails/{template}.txt", context),
        html=render_to_string(f"emails/{template}.html", context),
        user=user,
        branch=branch,
        template_key=template,
        attachments=attachments,
        dedupe_key=dedupe_key,
    )


def working_hours(start: datetime, end: datetime) -> float:
    """Hours between two moments, counting Monday to Saturday from 9 am to 6 pm."""
    start, end = timezone.localtime(start), timezone.localtime(end)
    total, day = timedelta(), start.date()
    while day <= end.date():
        if day.weekday() < 6:
            opens = timezone.make_aware(datetime.combine(day, time(9)))
            closes = timezone.make_aware(datetime.combine(day, time(18)))
            total += max(min(end, closes) - max(start, opens), timedelta())
        day += timedelta(days=1)
    return total.total_seconds() / 3600


def format_inr(value) -> str:
    """Rupees with Indian digit grouping: 1234567.5 -> ₹12,34,567.50"""
    amount = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    sign = "-" if amount < 0 else ""
    whole, paise = f"{abs(amount):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    text = ",".join([*groups, tail])
    return f"{sign}₹{text}" + (f".{paise}" if paise != "00" else "")


def whatsapp_link(phone: str, text: str = "") -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}" + (f"?text={quote(text)}" if text else "")


def clean_indian_phone(value: str) -> str:
    """Validate a 10-digit Indian mobile number; returns it as 10 digits."""
    digits = "".join(ch for ch in value or "" if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise ValidationError("Enter a 10-digit Indian mobile number.")
    return digits


def validate_image(upload):
    """Images: real JPEG, PNG or WebP, up to MAX_IMAGE_MB."""
    from PIL import Image, UnidentifiedImageError

    if upload.size > settings.MAX_IMAGE_MB * 1024 * 1024:
        raise ValidationError(
            f"The image must be {settings.MAX_IMAGE_MB} MB or smaller."
        )
    try:
        upload.seek(0)
        kind = Image.open(upload).format
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        kind = None
    upload.seek(0)
    if kind not in IMAGE_TYPES:
        raise ValidationError("Upload a JPG, PNG or WebP image.")
    return upload


def validate_document(upload):
    """Documents: PDF, JPG or PNG by extension and content, up to MAX_DOCUMENT_MB."""
    from pathlib import PurePath

    if upload.size > settings.MAX_DOCUMENT_MB * 1024 * 1024:
        raise ValidationError(
            f"The file must be {settings.MAX_DOCUMENT_MB} MB or smaller."
        )
    magic = DOCUMENT_TYPES.get(PurePath(upload.name).suffix.lower())
    upload.seek(0)
    start = upload.read(8)
    upload.seek(0)
    if magic is None or not start.startswith(magic):
        raise ValidationError("Upload a PDF, JPG or PNG file.")
    return upload


def check_year(value) -> None:
    """Form validator. A mistyped year such as 0026 or 9999 breaks sums with dates."""
    if not 1900 <= value.year <= 2100:
        raise ValidationError("Enter a year between 1900 and 2100.")


def day_from_param(text: str | None) -> date | None:
    """The day a web address asks for, as 2026-12-31. None when it is not a real one."""
    try:
        day = date.fromisoformat(text or "")
        check_year(day)
    except (ValueError, ValidationError):
        return None
    return day


def _clean_ip(text: str) -> str | None:
    """A real address without its port, or None."""
    text = text.strip()
    if text.startswith("["):  # [2001:db8::1]:443
        text = text[1:].partition("]")[0]
    elif text.count(":") == 1:  # 203.0.113.7:443
        text = text.partition(":")[0]
    try:
        return str(ip_address(text))
    except ValueError:
        return None


def client_ip(request) -> str | None:
    """The address of the visitor, also behind the proxy of a web host.

    Each proxy adds the address it saw at the end of X-Forwarded-For, so only the last
    TRUSTED_PROXY_COUNT entries are true. Visitors can write the others themselves.
    """
    direct = request.META.get("REMOTE_ADDR") or None
    if settings.CLIENT_IP_HEADER:
        return _clean_ip(request.headers.get(settings.CLIENT_IP_HEADER, "")) or direct
    count = settings.TRUSTED_PROXY_COUNT
    if count:
        seen = request.headers.get("X-Forwarded-For", "").split(",")
        if len(seen) >= count:
            return _clean_ip(seen[-count]) or direct
    return direct


def address_key(request) -> str:
    """The address for counting. One home with IPv6 has billions, so its network counts."""
    address = client_ip(request) or "unknown"
    if ":" in address:
        return str(ip_network(f"{address}/64", strict=False))
    return address
