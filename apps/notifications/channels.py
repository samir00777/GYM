import logging

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.template.loader import render_to_string

logger = logging.getLogger("gainzfit.channels")


def absolute_link(link: str) -> str:
    """Full address for a link inside the site; '' while SITE_URL is not set."""
    if link.startswith(("http://", "https://")):
        return link
    site = getattr(settings, "SITE_URL", "").rstrip("/")
    return f"{site}{link}" if site and link else ""


class BaseChannel:
    """One way to reach a person outside the app."""

    name = ""

    def address(self, user) -> str:
        return user.phone

    def send(self, user, title: str, message: str, link: str = "") -> None:
        raise NotImplementedError(f"{type(self).__name__} must define send().")


class EmailChannel(BaseChannel):
    name = "email"

    def address(self, user) -> str:
        return user.email

    def send(self, user, title: str, message: str, link: str = "") -> None:
        from apps.core.models import SiteSetting

        context = {
            "SITE_NAME": SiteSetting.load().gym_name,
            "name": user.first_name,
            "title": title,
            "message": message,
            "link": absolute_link(link),
        }
        send_mail(
            title,
            render_to_string("emails/notification.txt", context),
            None,
            [self.address(user)],
            html_message=render_to_string("emails/notification.html", context),
        )


class PhoneChannel(BaseChannel):
    """Prints to the log until a provider is connected."""

    setting = ""
    label = ""

    def send(self, user, title: str, message: str, link: str = "") -> None:
        backend = getattr(settings, self.setting, "")
        if backend != "console":
            raise ImproperlyConfigured(
                f'{self.setting} is "{backend}", but only "console" is built in. '
                f'Set it to "console" or add the provider to {type(self).__name__}.'
            )
        text = " ".join(part for part in (title, message, absolute_link(link)) if part)
        logger.info("%s to %s: %s", self.label, self.address(user), text)


class SMSChannel(PhoneChannel):
    name = "sms"
    setting = "SMS_BACKEND"
    label = "SMS"

    def send(self, user, title: str, message: str, link: str = "") -> None:
        super().send(user, title, message, link)


class WhatsAppChannel(PhoneChannel):
    name = "whatsapp"
    setting = "WHATSAPP_BACKEND"
    label = "WhatsApp"

    def send(self, user, title: str, message: str, link: str = "") -> None:
        super().send(user, title, message, link)
