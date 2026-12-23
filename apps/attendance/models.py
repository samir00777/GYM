import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core.models import TimeStampedModel


class CheckIn(TimeStampedModel):
    class Method(models.TextChoices):
        QR = "QR", "QR code"
        PIN = "PIN", "PIN"
        MANUAL = "MANUAL", "Front desk"
        TRIAL = "TRIAL", "Trial pass"

    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="checkins",
        help_text="Empty for a trial visitor",
    )
    trial_pass = models.ForeignKey(
        "enquiries.TrialPass",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="checkins",
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="checkins"
    )
    checked_in_at = models.DateTimeField(default=timezone.now, db_index=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=10, choices=Method.choices)

    class Meta:
        ordering = ["-checked_in_at"]
        verbose_name = "check-in"

    def __str__(self):
        who = self.member or self.trial_pass
        return f"{who}, {timezone.localtime(self.checked_in_at):%d %b %I:%M %p}"

    def duration_minutes(self):
        end = self.checked_out_at or timezone.now()
        return int((end - self.checked_in_at).total_seconds() // 60)

    def check_out(self):
        if self.checked_out_at is None:
            self.checked_out_at = timezone.now()
            self.save(update_fields=["checked_out_at", "updated_at"])


class AccessPIN(TimeStampedModel):
    member = models.OneToOneField(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="access_pin"
    )
    pin_hash = models.CharField(max_length=200)

    class Meta:
        ordering = ["member"]
        verbose_name = "access PIN"

    def __str__(self):
        return f"PIN of {self.member}"

    def set_pin(self, pin):
        self.pin_hash = make_password(pin)
        self.save()

    def check_pin(self, pin):
        return check_password(pin, self.pin_hash)


class OccupancySnapshot(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="snapshots"
    )
    taken_at = models.DateTimeField(default=timezone.now, db_index=True)
    count = models.PositiveIntegerField()

    class Meta:
        ordering = ["-taken_at"]

    def __str__(self):
        return f"{self.branch}: {self.count} at {timezone.localtime(self.taken_at):%d %b %H:%M}"


def _hash(text: str) -> str:
    """Only this is stored, so a copy of the database opens no kiosk."""
    return salted_hmac("attendance.kiosk", text, algorithm="sha256").hexdigest()


class KioskDevice(TimeStampedModel):
    """A tablet at the entrance. It has a cookie of its own and no user account."""

    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="kiosks"
    )
    name = models.CharField(max_length=60, help_text="For example: tablet at the door")
    token_hash = models.CharField(max_length=64, blank=True, editable=False)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["branch", "name"]

    def __str__(self):
        return f"{self.name}, {self.branch}"

    def new_token(self) -> str:
        """Connect a tablet. The one that was connected before stops working."""
        token = secrets.token_urlsafe(32)
        self.token_hash, self.is_active = _hash(token), True
        self.save()
        return token

    def check_token(self, token: str) -> bool:
        return (
            self.is_active
            and bool(self.token_hash)
            and constant_time_compare(self.token_hash, _hash(token))
        )

    def block(self) -> None:
        self.is_active, self.token_hash = False, ""
        self.save()
        self.codes.all().delete()

    def is_online(self) -> bool:
        """The kiosk page reports every minute."""
        limit = timezone.now() - timedelta(minutes=3)
        return bool(self.token_hash and self.last_seen_at and self.last_seen_at > limit)


class KioskPairingCode(TimeStampedModel):
    """Eight characters that connect a tablet, once, within ten minutes."""

    LIFETIME = timedelta(minutes=10)

    device = models.ForeignKey(
        KioskDevice, on_delete=models.CASCADE, related_name="codes"
    )
    code_hash = models.CharField(max_length=64, unique=True, editable=False)
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Code for {self.device}"

    @staticmethod
    def hash(code: str) -> str:
        return _hash("".join(code.split()).replace("-", "").upper())

    def is_valid(self) -> bool:
        return self.expires_at > timezone.now()
