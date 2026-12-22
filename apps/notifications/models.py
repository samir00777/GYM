from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel


class Notification(TimeStampedModel):
    class Category(models.TextChoices):
        BOOKING = "BOOKING", "Bookings"
        MEMBERSHIP = "MEMBERSHIP", "Membership"
        TRAINING = "TRAINING", "Training"
        COMMUNITY = "COMMUNITY", "Community"
        STORE = "STORE", "Store"
        GENERAL = "GENERAL", "General"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    title = models.CharField(max_length=120)
    message = models.CharField(max_length=300, blank=True)
    link = models.CharField(max_length=200, blank=True)
    category = models.CharField(
        max_length=12, choices=Category.choices, default=Category.GENERAL
    )
    is_read = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def mark_read(self):
        if not self.is_read:
            self.is_read = True
            self.save(update_fields=["is_read", "updated_at"])


class NotificationPreference(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preference",
    )
    email_on = models.BooleanField("email", default=True)
    sms_on = models.BooleanField("SMS", default=False)
    whatsapp_on = models.BooleanField("WhatsApp", default=False)
    quiet_start = models.TimeField(null=True, blank=True)
    quiet_end = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ["user"]

    def __str__(self):
        return f"Preferences of {self.user}"

    def in_quiet_hours(self, at=None):
        if not self.quiet_start or not self.quiet_end:
            return False
        now = timezone.localtime(at).time()
        if self.quiet_start <= self.quiet_end:
            return self.quiet_start <= now < self.quiet_end
        return now >= self.quiet_start or now < self.quiet_end

    def allows(self, channel, at=None):
        """Whether channel ('email', 'sms' or 'whatsapp') may be used at that moment."""
        if not getattr(self, f"{channel}_on", False):
            return False
        return channel == "email" or not self.in_quiet_hours(at)


class Reminder(TimeStampedModel):
    class Channel(models.TextChoices):
        ALL = "all", "In-app and every allowed channel"
        EMAIL = "email", "Email"
        SMS = "sms", "SMS"
        WHATSAPP = "whatsapp", "WhatsApp"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reminders"
    )
    channel = models.CharField(
        max_length=10, choices=Channel.choices, default=Channel.ALL
    )
    send_at = models.DateTimeField(db_index=True)
    template_key = models.CharField(max_length=40)
    context = models.JSONField(default=dict, blank=True)
    dedupe_key = models.CharField(max_length=120, unique=True, null=True, blank=True)
    sent = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["send_at"]

    def __str__(self):
        return f"{self.template_key} for {self.user}"

    def send(self):
        """Deliver once. Returns False if it was already sent."""
        from .services import deliver_reminder

        if not Reminder.objects.filter(pk=self.pk, sent=False).update(sent=True):
            return False
        self.sent = True
        deliver_reminder(self)
        return True
