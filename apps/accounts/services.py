from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.core import ratelimit
from apps.core.utils import send_templated_email

from .models import EmailVerificationToken, User

DAY = 24 * 3600
# Wrong tries for one account, and how long it then waits.
LOGIN_WAITS = ((10, 15 * 60), (5, 60))
WARN_OWNER_AT = 20
# High, because everybody on the Wi-Fi of a gym shares one address.
ADDRESS_TRIES, ADDRESS_WINDOW = 100, 15 * 60


def login_is_blocked(email: str, address: str) -> int:
    """Seconds until this account or this address may try again, 0 when it may now.

    Accounts that do not exist behave the same, so nobody can find out which ones do.
    """
    return max(
        ratelimit.is_blocked("login-wait", email),
        ratelimit.is_blocked("login-address", address),
    )


def record_login_failure(email: str, address: str) -> None:
    """Count a wrong password for the account and for the address, each on its own."""
    ratelimit.hit("login-address", address, ADDRESS_TRIES, ADDRESS_WINDOW)
    tries = ratelimit.hit("login-tries", email, WARN_OWNER_AT, DAY)
    for limit, seconds in LOGIN_WAITS:
        if tries >= limit:
            ratelimit.block("login-wait", email, seconds)
            break
    if tries == WARN_OWNER_AT:
        owner = User.objects.filter(email__iexact=email, is_active=True).first()
        if owner:
            send_templated_email(
                "Many wrong passwords for your account",
                "login_warning",
                {"user": owner, "tries": tries},
                owner.email,
                user=owner,
            )


def clear_login_failures(email: str) -> None:
    """After the right password the account starts from zero."""
    ratelimit.clear("login-tries", email)
    ratelimit.clear("login-wait", email)


def send_verification_email(user: User, request) -> str:
    """Email a fresh confirmation link and return it."""
    token = EmailVerificationToken.objects.create(user=user)
    link = request.build_absolute_uri(
        reverse("accounts:verify_email", args=[token.token])
    )
    send_templated_email(
        "Confirm your email",
        "verify_email",
        {"user": user, "link": link},
        user.email,
        user=user,
    )
    return link


def resend_verification_email(user: User, request) -> None:
    """Send the link again, at most once every two minutes."""
    recent = timezone.now() - timedelta(minutes=2)
    if not user.email_tokens.filter(created_at__gte=recent).exists():
        send_verification_email(user, request)
