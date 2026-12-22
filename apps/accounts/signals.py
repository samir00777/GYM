from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver

from apps.core.utils import client_ip

from .models import LoginActivity, User


def _details(request):
    if request is None:
        return {}
    return {
        "ip_address": client_ip(request),
        "user_agent": request.META.get("HTTP_USER_AGENT", "")[:300],
    }


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    LoginActivity.objects.create(user=user, success=True, **_details(request))


@receiver(user_login_failed)
def log_user_login_failed(sender, credentials, request=None, **kwargs):
    user = User.objects.filter(email__iexact=credentials.get("username") or "").first()
    LoginActivity.objects.create(user=user, success=False, **_details(request))
