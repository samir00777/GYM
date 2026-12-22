from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.utils import timezone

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
