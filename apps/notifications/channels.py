import logging
from base64 import b64decode

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger("gainzfit.channels")

# Addresses without a mailbox: sample people, test members and the first admin of a demo
# on Vercel. Real mail to them comes back and harms the name of the sender.
NO_MAILBOX = ("example.com", ".test", ".local", ".invalid", ".vercel.app")


def has_mailbox(address: str) -> bool:
    return not address.lower().endswith(NO_MAILBOX)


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

    def compose(self, user, title: str, message: str, link: str = "") -> dict:
        """The texts of a Delivery for this channel."""
        text = " ".join(part for part in (title, message, absolute_link(link)) if part)
        return {"subject": title, "body": text}

    def send(self, delivery) -> str:
        """Hand one Delivery to the provider. Returns the provider's number for it."""
        raise NotImplementedError(f"{type(self).__name__} must define send().")


class EmailChannel(BaseChannel):
    name = "email"

    def address(self, user) -> str:
        return user.email

    def compose(self, user, title: str, message: str, link: str = "") -> dict:
        from apps.core.models import SiteSetting

        context = {
            "SITE_NAME": SiteSetting.load().gym_name,
            "name": user.first_name,
            "title": title,
            "message": message,
            "link": absolute_link(link),
        }
        return {
            "subject": title,
            "body": render_to_string("emails/notification.txt", context),
            "html": render_to_string("emails/notification.html", context),
        }

    def send(self, delivery) -> str:
        is_real = settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")
        if is_real and not has_mailbox(delivery.address):
            logger.info("Message %s has a test address and stays here", delivery.pk)
            return "not sent: test address"
        email = EmailMultiAlternatives(
            delivery.subject, delivery.body, to=[delivery.address]
        )
        if delivery.html:
            email.attach_alternative(delivery.html, "text/html")
        for name, content, kind in delivery.attachments:
            data = b64decode(content)
            email.attach(
                name, data.decode() if kind.startswith("text/") else data, kind
            )
        email.send()
        return ""


class PhoneChannel(BaseChannel):
    """Prints to the log until a provider is connected."""

    setting = ""
    label = ""

    def send(self, delivery) -> str:
        backend = getattr(settings, self.setting, "")
        if backend != "console":
            raise ImproperlyConfigured(
                f'{self.setting} is "{backend}", but only "console" is built in. '
                f'Set it to "console" or add the provider to {type(self).__name__}.'
            )
        logger.info("%s to %s: %s", self.label, delivery.address, delivery.body)
        return ""


class SMSChannel(PhoneChannel):
    name = "sms"
    setting = "SMS_BACKEND"
    label = "SMS"


class WhatsAppChannel(PhoneChannel):
    name = "whatsapp"
    setting = "WHATSAPP_BACKEND"
    label = "WhatsApp"
