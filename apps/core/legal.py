"""Legal pages and the record of who agreed to what."""

import re
from datetime import timedelta
from pathlib import Path

import nh3
from django.conf import settings
from django.utils import timezone
from django.utils.safestring import mark_safe
from markdown_it import MarkdownIt

from .models import ConsentRecord, LegalDocument, SiteSetting, TaxRegistration
from .utils import client_ip

DRAFTS = Path(__file__).parent / "legal_texts"
# A placeholder in a text: {{ gym }}
PLACEHOLDER = re.compile(r"{{ (\w+) }}")
Purpose = ConsentRecord.Purpose
# The sign-up asks for these, and an important change is shown at the next login.
NEEDED = {Purpose.TERMS: "terms", Purpose.PRIVACY: "privacy"}
# These can be given and withdrawn at any time. The others end with the account.
FREE_CHOICES = (Purpose.HEALTH, Purpose.OFFERS_EMAIL, Purpose.OFFERS_WHATSAPP)


def load_drafts(document_model=LegalDocument) -> int:
    """Save the first version of each legal page that does not exist yet."""
    created = 0
    for path in sorted(DRAFTS.glob("*.md")):
        if document_model.objects.filter(kind=path.stem, language="en").exists():
            continue
        title, _, body = path.read_text(encoding="utf-8").partition("\n")
        document_model.objects.create(
            kind=path.stem,
            language="en",
            title=title.removeprefix("# ").strip(),
            body=body.strip(),
            effective_from=timezone.localdate(),
            is_current=True,
        )
        created += 1
    return created


def _facts() -> dict:
    """What the texts say about the gym and its rules, always as they are now."""
    from apps.classes import services as classes
    from apps.notifications.services import KEEP_DELIVERIES
    from apps.store.services import GIFT_CARD_DAYS

    site = SiteSetting.load()
    company = TaxRegistration.objects.filter(is_active=True).first()

    def days(span: timedelta) -> str:
        return str(span.days)

    return {
        "legal_name": site.legal_name or (company.legal_name if company else ""),
        "legal_address": site.legal_address or (company.address if company else ""),
        "phone": site.phone,
        "email": site.email,
        "complaints_name": site.complaints_name,
        "complaints_email": site.complaints_email or site.email,
        "delivery_time": site.delivery_time,
        "cancel_hours": str(settings.CLASS_FREE_CANCEL_HOURS),
        "strike_limit": str(classes.STRIKE_LIMIT),
        "strike_window": days(classes.STRIKE_WINDOW),
        "strike_block": days(classes.STRIKE_BLOCK),
        "gift_days": str(GIFT_CARD_DAYS),
        "message_days": days(KEEP_DELIVERIES),
    }


def document_html(document: LegalDocument) -> str:
    """The text as safe HTML. A fact that is missing is shown as missing."""
    facts = _facts()

    def fill(match) -> str:
        name = match[1]
        return facts.get(name) or f"[to be added: {name.replace('_', ' ')}]"

    text = PLACEHOLDER.sub(fill, document.body)
    html = MarkdownIt("commonmark").enable("table").render(text)
    # nh3 removes scripts and everything else that does not belong in a text.
    return mark_safe(nh3.clean(html, link_rel="noopener"))  # noqa: S308


def record_consent(
    purpose: str, *, source: str, request=None, user=None, email: str = ""
) -> ConsentRecord:
    """Remember that somebody agreed: to which text, when, and from where."""
    if request is not None and user is None and request.user.is_authenticated:
        user = request.user
    return ConsentRecord.objects.create(
        purpose=purpose,
        user=user,
        email="" if user else email.lower(),
        document=LegalDocument.current(NEEDED.get(purpose, "privacy")),
        ip_address=client_ip(request) if request is not None else None,
        source=source,
    )


def open_consents(purpose: str, *, user=None, email: str = ""):
    records = ConsentRecord.objects.filter(purpose=purpose, withdrawn_at=None)
    if user is not None:
        return records.filter(user=user)
    return records.filter(email__iexact=email, user=None)


def has_consent(user, purpose: str) -> bool:
    return open_consents(purpose, user=user).exists()


def withdraw_consent(purpose: str, *, user=None, email: str = "") -> int:
    return open_consents(purpose, user=user, email=email).update(
        withdrawn_at=timezone.now()
    )


def changed_documents(user) -> list[LegalDocument]:
    """Texts with an important change that this member has not agreed to yet."""
    if not user.is_member():
        return []
    changed = []
    for kind in NEEDED.values():
        versions = LegalDocument.objects.filter(kind=kind, language="en")
        current = versions.filter(is_current=True).first()
        if current is None:
            continue
        agreed = versions.filter(consents__user=user).order_by("-version").first()
        newer = versions.filter(
            version__gt=agreed.version if agreed else 0, version__lte=current.version
        )
        # Also when the important version was followed by a small correction.
        if newer.filter(is_important=True, effective_from__isnull=False).exists():
            changed.append(current)
    return changed


def record_visitor(request, email: str, *, offers: bool, source: str) -> None:
    """After an enquiry, a trial pass or a tour that a visitor asked for."""
    if not email and not request.user.is_authenticated:
        return
    record_consent(Purpose.PRIVACY, source=source, request=request, email=email)
    if offers:
        record_consent(
            Purpose.OFFERS_EMAIL, source=source, request=request, email=email
        )
