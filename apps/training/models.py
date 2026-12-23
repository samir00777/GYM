from decimal import Decimal

from django.conf import settings
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel, private_storage

SCALE = [MinValueValidator(1), MaxValueValidator(5)]


class Mode(models.TextChoices):
    IN_PERSON = "IN_PERSON", "In person"
    ONLINE = "ONLINE", "Online"


class PTPackage(TimeStampedModel):
    trainer = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="packages",
        help_text="Leave empty if any trainer can deliver it",
    )
    title = models.CharField(max_length=100)
    sessions_count = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    validity_days = models.PositiveSmallIntegerField(default=60)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="GST included",
    )
    sac_or_hsn = models.CharField(
        "SAC or HSN code",
        max_length=8,
        blank=True,
        validators=[RegexValidator(r"^\d{4,8}$", "Use 4 to 8 digits.")],
        help_text="Stands on the invoice. Your accountant knows it.",
    )
    gst_percent = models.DecimalField(
        "GST percent",
        max_digits=4,
        decimal_places=2,
        default=Decimal("18"),
        validators=[MinValueValidator(0)],
        help_text="The GST rate that is inside the price",
    )
    session_minutes = models.PositiveSmallIntegerField(default=60)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.IN_PERSON)
    includes_nutrition = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["price"]
        verbose_name = "PT package"

    def __str__(self):
        return self.title

    def price_per_session(self):
        return round(self.price / self.sessions_count, 2)


class PTPurchase(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="pt_purchases"
    )
    package = models.ForeignKey(
        PTPackage, on_delete=models.PROTECT, related_name="purchases"
    )
    trainer = models.ForeignKey(
        "trainers.TrainerProfile", on_delete=models.PROTECT, related_name="pt_purchases"
    )
    payment = models.OneToOneField(
        "billing.Payment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pt_purchase",
    )
    sessions_used = models.PositiveSmallIntegerField(default=0)
    expires_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "PT purchase"

    def __str__(self):
        return f"{self.package} for {self.member}"

    def sessions_left(self):
        return max(0, self.package.sessions_count - self.sessions_used)

    def is_active(self):
        """Paid, not expired and with sessions left."""
        paid = self.payment is not None and self.payment.status in self.payment.MONEY_IN
        in_date = (
            self.expires_on is not None and self.expires_on >= timezone.localdate()
        )
        return paid and in_date and self.sessions_left() > 0


class PTSession(TimeStampedModel):
    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "Requested"
        CONFIRMED = "CONFIRMED", "Confirmed"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    purchase = models.ForeignKey(
        PTPurchase, on_delete=models.CASCADE, related_name="sessions"
    )
    trainer = models.ForeignKey(
        "trainers.TrainerProfile", on_delete=models.CASCADE, related_name="pt_sessions"
    )
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="pt_sessions"
    )
    branch = models.ForeignKey(
        "core.Branch",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="pt_sessions",
    )
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField()
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.IN_PERSON)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.REQUESTED
    )
    meeting_link = models.URLField(blank=True)

    class Meta:
        ordering = ["starts_at"]
        verbose_name = "PT session"

    def __str__(self):
        return f"{self.member} with {self.trainer}, {timezone.localtime(self.starts_at):%d %b %I:%M %p}"

    def confirm(self):
        if self.status != self.Status.REQUESTED:
            return False
        self.status = self.Status.CONFIRMED
        self.save(update_fields=["status", "updated_at"])
        return True

    def complete(self):
        """Finish a confirmed session and use up one session of the package."""
        if self.status != self.Status.CONFIRMED:
            return False
        self.status = self.Status.COMPLETED
        self.save(update_fields=["status", "updated_at"])
        PTPurchase.objects.filter(pk=self.purchase_id).update(
            sessions_used=models.F("sessions_used") + 1
        )
        return True

    def cancel(self):
        if self.status not in (self.Status.REQUESTED, self.Status.CONFIRMED):
            return False
        self.status = self.Status.CANCELLED
        self.save(update_fields=["status", "updated_at"])
        return True


class SessionNote(TimeStampedModel):
    session = models.OneToOneField(
        PTSession, on_delete=models.CASCADE, related_name="note"
    )
    summary = models.TextField(max_length=1500)
    exercises_done = models.TextField(max_length=1500, blank=True)
    member_rating = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=SCALE
    )
    next_focus = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Notes: {self.session}"


class ClientAssignment(TimeStampedModel):
    trainer = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.CASCADE,
        related_name="client_assignments",
    )
    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="trainer_assignments",
    )
    program = models.ForeignKey(
        "programs.Program",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    meal_plan = models.ForeignKey(
        "nutrition.MealPlan",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["trainer", "member"],
                condition=models.Q(is_active=True),
                name="one_active_assignment",
            )
        ]

    def __str__(self):
        return f"{self.trainer} coaches {self.member}"


class Message(TimeStampedModel):
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_messages"
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_messages",
    )
    text = models.TextField(max_length=2000, blank=True)
    attachment = models.FileField(
        upload_to="messages/", storage=private_storage, blank=True
    )
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.sender} to {self.recipient}: {self.text[:40]}"


class CoachCheckIn(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="coach_checkins"
    )
    trainer = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.CASCADE,
        related_name="coach_checkins",
    )
    week_start = models.DateField()
    weight_kg = models.DecimalField(max_digits=5, decimal_places=1)
    energy = models.PositiveSmallIntegerField(
        validators=SCALE, help_text="1 low, 5 high"
    )
    sleep_hours = models.DecimalField(max_digits=3, decimal_places=1)
    adherence = models.PositiveSmallIntegerField(
        validators=[MaxValueValidator(100)],
        help_text="Percent of the plan you followed",
    )
    notes = models.TextField(max_length=1000, blank=True)
    trainer_reply = models.TextField(max_length=1000, blank=True)

    class Meta:
        ordering = ["-week_start"]
        constraints = [
            models.UniqueConstraint(
                fields=["member", "trainer", "week_start"], name="one_checkin_per_week"
            )
        ]

    def __str__(self):
        return f"{self.member}, week of {self.week_start:%d %b}"
