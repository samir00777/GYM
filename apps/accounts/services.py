from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.core.utils import send_templated_email

from .models import EmailVerificationToken, User


def send_verification_email(user: User, request) -> str:
    """Email a fresh confirmation link and return it."""
    token = EmailVerificationToken.objects.create(user=user)
    link = request.build_absolute_uri(
        reverse("accounts:verify_email", args=[token.token])
    )
    send_templated_email(
        "Confirm your email", "verify_email", {"user": user, "link": link}, user.email
    )
    return link


def resend_verification_email(user: User, request) -> None:
    """Send the link again, at most once every two minutes."""
    recent = timezone.now() - timedelta(minutes=2)
    if not user.email_tokens.filter(created_at__gte=recent).exists():
        send_verification_email(user, request)
