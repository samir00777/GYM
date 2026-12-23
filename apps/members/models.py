import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.core.tax import validate_gstin


def new_qr_token():
    return secrets.token_urlsafe(24)


def new_referral_code():
    return secrets.token_hex(4).upper()


class MemberProfile(TimeStampedModel):
    class Goal(models.TextChoices):
        LOSE_FAT = "LOSE_FAT", "Lose fat"
        BUILD_MUSCLE = "BUILD_MUSCLE", "Build muscle"
        GAIN_STRENGTH = "GAIN_STRENGTH", "Gain strength"
        GET_FIT = "GET_FIT", "Get fit"

    class Level(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate"
        ADVANCED = "ADVANCED", "Advanced"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="member_profile",
    )
    # Null until the row has a number; an empty text would not be unique.
    member_code = models.CharField(  # noqa: DJ001
        max_length=12, unique=True, null=True, editable=False
    )
    branch = models.ForeignKey(
        "core.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="members",
    )
    height_cm = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True
    )
    weight_kg = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True
    )
    goal = models.CharField(max_length=20, choices=Goal.choices, default=Goal.GET_FIT)
    experience_level = models.CharField(
        max_length=20, choices=Level.choices, default=Level.BEGINNER
    )
    medical_notes = models.TextField(blank=True)
    emergency_name = models.CharField(max_length=80, blank=True)
    emergency_phone = models.CharField(max_length=15, blank=True)
    company_name = models.CharField(max_length=150, blank=True)
    company_gstin = models.CharField(
        "company's GSTIN", max_length=15, blank=True, validators=[validate_gstin]
    )
    referral_code = models.CharField(
        max_length=12, unique=True, default=new_referral_code, editable=False
    )
    qr_token = models.CharField(
        max_length=40, unique=True, default=new_qr_token, editable=False
    )
    paper_declaration_on = models.DateField(
        null=True,
        blank=True,
        help_text="The health declaration was signed on paper on this day",
    )
    has_card = models.BooleanField(
        default=False, help_text="A printed code opens the door as well"
    )
    code_version = models.PositiveSmallIntegerField(
        default=1, editable=False, help_text="A new number makes a new key on the phone"
    )
    joined_on = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["-joined_on", "-id"]

    def __str__(self):
        return f"{self.user} ({self.member_code})"

    def checkin_key(self) -> str:
        """The secret with which the phone makes the changing QR code."""
        from apps.attendance.services import checkin_key

        return checkin_key(self)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.member_code:
            self.member_code = self.generate_member_code()
            type(self).objects.filter(pk=self.pk).update(member_code=self.member_code)

    def get_absolute_url(self):
        return reverse("members:staff_detail", args=[self.pk])

    def generate_member_code(self):
        return f"GF-{self.pk:06d}"

    def bmi(self):
        if not self.height_cm or not self.weight_kg:
            return None
        metres = Decimal(self.height_cm) / 100
        return round(Decimal(self.weight_kg) / (metres * metres), 1)

    def active_subscription(self):
        """The membership running today, frozen ones included; None if there is none."""
        today = timezone.localdate()
        return (
            self.subscriptions.filter(
                status__in=["ACTIVE", "FROZEN"],
                start_date__lte=today,
                end_date__gte=today,
            )
            .select_related("plan", "branch")
            .order_by("-end_date")
            .first()
        )

    def has_active_membership(self):
        subscription = self.active_subscription()
        return bool(subscription and subscription.is_active())


class FitnessGoal(TimeStampedModel):
    class GoalType(models.TextChoices):
        WEIGHT = "WEIGHT", "Body weight"
        BODY_FAT = "BODY_FAT", "Body fat"
        LIFT = "LIFT", "Lift a weight"
        VISITS = "VISITS", "Gym visits"
        OTHER = "OTHER", "Something else"

    member = models.ForeignKey(
        MemberProfile, on_delete=models.CASCADE, related_name="goals"
    )
    goal_type = models.CharField(max_length=20, choices=GoalType.choices)
    start_value = models.DecimalField(max_digits=7, decimal_places=1)
    current_value = models.DecimalField(
        max_digits=7, decimal_places=1, null=True, blank=True
    )
    target_value = models.DecimalField(max_digits=7, decimal_places=1)
    unit = models.CharField(max_length=20, default="kg")
    target_date = models.DateField()
    achieved = models.BooleanField(default=False)

    class Meta:
        ordering = ["achieved", "target_date"]

    def __str__(self):
        return f"{self.get_goal_type_display()}: {self.target_value} {self.unit}"

    def progress_percent(self):
        if self.achieved:
            return 100
        distance = self.target_value - self.start_value
        current = self.start_value if self.current_value is None else self.current_value
        if not distance:
            return 100
        return max(0, min(100, round((current - self.start_value) * 100 / distance)))


class HealthDeclaration(TimeStampedModel):
    member = models.ForeignKey(
        MemberProfile, on_delete=models.CASCADE, related_name="health_declarations"
    )
    answers = models.JSONField(default=dict)
    has_risk = models.BooleanField(default=False)
    waiver_accepted = models.BooleanField(default=False)
    signed_name = models.CharField(max_length=100)
    signed_at = models.DateTimeField(default=timezone.now)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-signed_at"]

    def __str__(self):
        return f"{self.member}, {self.signed_at:%d %b %Y}"

    def requires_doctor_clearance(self):
        return self.has_risk


class MemberNote(TimeStampedModel):
    member = models.ForeignKey(
        MemberProfile, on_delete=models.CASCADE, related_name="notes"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    note = models.TextField(max_length=1000)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.note[:50]


class GuardianConsent(TimeStampedModel):
    """The parent or legal guardian of a member under 18."""

    class Relation(models.TextChoices):
        PARENT = "PARENT", "Mother or father"
        GUARDIAN = "GUARDIAN", "Legal guardian"

    member = models.OneToOneField(
        MemberProfile, on_delete=models.CASCADE, related_name="guardian"
    )
    name = models.CharField(max_length=100)
    relation = models.CharField(max_length=10, choices=Relation.choices)
    phone = models.CharField(max_length=15)
    signed_name = models.CharField(max_length=100)
    signed_at = models.DateTimeField(default=timezone.now)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    def __str__(self):
        return f"{self.name} for {self.member.user}"

    def is_confirmed(self) -> bool:
        """The front desk has seen the parent and an identity card."""
        return self.confirmed_at is not None
