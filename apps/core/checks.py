"""Questions the site asks itself before it goes live. Run by every manage.py command."""

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


def _is_live() -> bool:
    return settings.IS_LIVE


@register(Tags.security)
def check_live_settings(app_configs, **kwargs):
    if not _is_live():
        return []
    found = []
    if settings.SECURE_PROXY_SSL_HEADER and not (
        settings.TRUSTED_PROXY_COUNT or settings.CLIENT_IP_HEADER
    ):
        found.append(
            Warning(
                "All visitors may share one address.",
                hint="Most hosts put a proxy in front of the site. Set "
                "TRUSTED_PROXY_COUNT in .env to the number of proxies, usually 1. "
                "Without it, the limits against abuse count all visitors together.",
                id="core.W001",
            )
        )
    if not settings.SITE_URL:
        found.append(
            Error(
                "SITE_URL is empty, so messages would have no links.",
                hint="Set SITE_URL=https://www.your-domain.com in .env.",
                id="core.E001",
            )
        )
    if settings.EMAIL_BACKEND.endswith(("console.EmailBackend", "dummy.EmailBackend")):
        # A public demo may run without email, a gym with real members may not.
        kind = Warning if settings.PAYMENT_GATEWAY in settings.TEST_GATEWAYS else Error
        found.append(
            kind(
                "No email is sent, so new members cannot confirm their address.",
                hint="Set EMAIL_BACKEND and the EMAIL_... lines in .env.",
                id="core.E002",
            )
        )
    return found + _payment_problems()


def _payment_problems():
    if settings.PAYMENT_GATEWAY != "razorpay":
        return []
    names = ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET")
    missing = [name for name in names if not getattr(settings, name)]
    if not missing:
        return []
    return [
        Error(
            f"Payments cannot work: {', '.join(missing)} missing.",
            hint="Copy the values from the Razorpay dashboard to .env. The webhook "
            "secret is the one you choose when you add the webhook address.",
            id="core.E003",
        )
    ]


@register(Tags.database)
def check_support_phone(app_configs, databases=None, **kwargs):
    """Runs with migrate, because the number is stored in the database."""
    if not _is_live() or not databases:
        return []
    from django.db import DatabaseError

    from .models import SiteSetting

    try:
        phone = SiteSetting.objects.values_list("phone", flat=True).first()
    except DatabaseError:  # The first migrate: there is no table yet.
        return []
    if phone:
        return []
    return [
        Warning(
            "The site has no support phone number.",
            hint="Add it at /admin/ under Site settings. Visitors see it when a form "
            "or a payment does not work.",
            id="core.W002",
        )
    ]
