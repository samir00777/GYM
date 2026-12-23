import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel


def new_trial_code():
    return "TRIAL-" + secrets.token_hex(4).upper()


class Enquiry(TimeStampedModel):
    class Status(models.TextChoices):
        NEW = "NEW", "New"
        CONTACTED = "CONTACTED", "Contacted"
        TOUR_BOOKED = "TOUR_BOOKED", "Tour booked"
        TRIAL = "TRIAL", "Trial"
        CONVERTED = "CONVERTED", "Converted"
        LOST = "LOST", "Lost"

    class Interest(models.TextChoices):
        MEMBERSHIP = "MEMBERSHIP", "Membership"
        CLASSES = "CLASSES", "Group classes"
        PERSONAL_TRAINING = "PERSONAL_TRAINING", "Personal training"
        CORPORATE = "CORPORATE", "Corporate plan"
        OTHER = "OTHER", "Something else"

    class Source(models.TextChoices):
        WEBSITE = "WEBSITE", "Website"
        INSTAGRAM = "INSTAGRAM", "Instagram"
        WALK_IN = "WALK_IN", "Walk-in"
        REFERRAL = "REFERRAL", "Referral"

    class PreferredTime(models.TextChoices):
        ANY = "ANY", "Any time"
        MORNING = "MORNING", "Morning"
        AFTERNOON = "AFTERNOON", "Afternoon"
        EVENING = "EVENING", "Evening"

    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=15)
    email = models.EmailField(blank=True)
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="enquiries"
    )
    interest = models.CharField(
        max_length=20, choices=Interest.choices, default=Interest.MEMBERSHIP
    )
    preferred_time = models.CharField(
        max_length=10, choices=PreferredTime.choices, default=PreferredTime.ANY
    )
    message = models.TextField(max_length=1000, blank=True)
    source = models.CharField(
        max_length=20, choices=Source.choices, default=Source.WEBSITE
    )
    utm_source = models.CharField(max_length=80, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NEW, db_index=True
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_enquiries",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "enquiries"

    def __str__(self):
        return f"{self.name} ({self.get_status_display()})"

    def mark_contacted(self):
        if self.status == self.Status.NEW:
            self.status = self.Status.CONTACTED
            self.save(update_fields=["status", "updated_at"])

    def convert(self):
        self.status = self.Status.CONVERTED
        self.save(update_fields=["status", "updated_at"])

    def age_hours(self):
        return int((timezone.now() - self.created_at).total_seconds() // 3600)


class FollowUp(TimeStampedModel):
    class Channel(models.TextChoices):
        CALL = "CALL", "Call"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        EMAIL = "EMAIL", "Email"

    enquiry = models.ForeignKey(
        Enquiry, on_delete=models.CASCADE, related_name="follow_ups"
    )
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="follow_ups",
    )
    channel = models.CharField(
        max_length=10, choices=Channel.choices, default=Channel.CALL
    )
    notes = models.TextField(max_length=1000)
    next_follow_up_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_channel_display()} with {self.enquiry.name}"


class TrialPass(TimeStampedModel):
    enquiry = models.OneToOneField(
        Enquiry, on_delete=models.CASCADE, related_name="trial_pass"
    )
    code = models.CharField(
        max_length=20, unique=True, default=new_trial_code, editable=False
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="trial_passes"
    )
    valid_on = models.DateField()
    used = models.BooleanField(default=False)

    class Meta:
        ordering = ["-valid_on"]
        verbose_name_plural = "trial passes"

    def __str__(self):
        return self.code

    def is_valid(self):
        return not self.used and self.valid_on == timezone.localdate()

    def redeem(self):
        """Use the pass once. Returns False if it is used or not for today."""
        if not self.is_valid():
            return False
        updated = TrialPass.objects.filter(pk=self.pk, used=False).update(used=True)
        self.used = True
        return bool(updated)
