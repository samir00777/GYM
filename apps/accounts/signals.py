from datetime import timedelta

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver
from django.utils import timezone

from apps.core.utils import address_key

from .models import LoginActivity, User
from .services import (
    LAST_SEEN,
    clear_login_failures,
    login_details,
    record_login_failure,
)


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    LoginActivity.objects.create(user=user, success=True, **login_details(request))
    clear_login_failures(user.email)
    if request is not None and (user.is_staff_role() or user.is_staff):
        # A fixed end: work on the site does not make the session longer.
        now = timezone.now()
        request.session.set_expiry(now + timedelta(hours=settings.STAFF_SESSION_HOURS))
        request.session[LAST_SEEN] = int(now.timestamp())


@receiver(user_login_failed)
def log_user_login_failed(sender, credentials, request=None, **kwargs):
    email = credentials.get("username") or ""
    user = User.objects.filter(email__iexact=email).first()
    LoginActivity.objects.create(user=user, success=False, **login_details(request))
    if request is not None:
        record_login_failure(email, address_key(request))
