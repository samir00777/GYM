from datetime import datetime, timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.trainers.models import WEEKDAYS


class ClassType(TimeStampedModel):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)
    description = models.TextField()
    intensity = models.PositiveSmallIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    calories_range = models.CharField(
        max_length=20, blank=True, help_text="For example 350-500"
    )
    colour = models.CharField(max_length=7, default="#C6FF00")
    duration_minutes = models.PositiveSmallIntegerField(default=60)
    image = models.ImageField(upload_to="classes/", blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Studio(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="studios"
    )
    name = models.CharField(max_length=80)
    capacity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    layout = models.JSONField(
        default=list,
        blank=True,
        help_text='Rows of spot labels, null for a gap: [["A1", "A2"], ["B1", null]]',
    )

    class Meta:
        ordering = ["branch", "name"]

    def __str__(self):
        return f"{self.name}, {self.branch}"


class ClassSchedule(TimeStampedModel):
    class_type = models.ForeignKey(
        ClassType, on_delete=models.CASCADE, related_name="schedules"
    )
    studio = models.ForeignKey(
        Studio, on_delete=models.CASCADE, related_name="schedules"
    )
    trainer = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.CASCADE,
        related_name="class_schedules",
    )
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS)
    start_time = models.TimeField()
    women_only = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["weekday", "start_time"]

    def __str__(self):
        return (
            f"{self.class_type}, {self.get_weekday_display()} {self.start_time:%H:%M}"
        )

    def generate_sessions(self, days=14):
        """Create the missing sessions for the next days. Returns how many were made."""
        if not self.is_active:
            return 0
        made = 0
        today = timezone.localdate()
        for offset in range(days):
            day = today + timedelta(days=offset)
            if day.weekday() != self.weekday:
                continue
            starts_at = timezone.make_aware(datetime.combine(day, self.start_time))
            if starts_at <= timezone.now():
                continue
            _, created = ClassSession.objects.get_or_create(
                studio=self.studio,
                starts_at=starts_at,
                defaults={
                    "class_type": self.class_type,
                    "trainer": self.trainer,
                    "ends_at": starts_at
                    + timedelta(minutes=self.class_type.duration_minutes),
                    "capacity": self.studio.capacity,
                    "women_only": self.women_only,
                },
            )
            made += created
        return made


class ClassSession(TimeStampedModel):
    class_type = models.ForeignKey(
        ClassType, on_delete=models.CASCADE, related_name="sessions"
    )
    studio = models.ForeignKey(
        Studio, on_delete=models.CASCADE, related_name="sessions"
    )
    trainer = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.CASCADE,
        related_name="class_sessions",
    )
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    women_only = models.BooleanField(default=False)
    is_online = models.BooleanField(default=False)
    stream_url = models.URLField(blank=True)
    is_cancelled = models.BooleanField(default=False)

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["studio", "starts_at"], name="one_class_per_studio_time"
            )
        ]

    def __str__(self):
        return f"{self.class_type}, {timezone.localtime(self.starts_at):%d %b %I:%M %p}"

    def spots_left(self):
        taken = self.bookings.exclude(status=ClassBooking.Status.CANCELLED).count()
        return max(0, self.capacity - taken)

    def is_full(self):
        return self.spots_left() == 0

    def can_cancel_free(self):
        cut_off = self.starts_at - timedelta(hours=settings.CLASS_FREE_CANCEL_HOURS)
        return timezone.now() <= cut_off


class ClassBooking(TimeStampedModel):
    class Status(models.TextChoices):
        BOOKED = "BOOKED", "Booked"
        ATTENDED = "ATTENDED", "Attended"
        NO_SHOW = "NO_SHOW", "No-show"
        CANCELLED = "CANCELLED", "Cancelled"

    session = models.ForeignKey(
        ClassSession, on_delete=models.CASCADE, related_name="bookings"
    )
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="class_bookings"
    )
    spot_label = models.CharField(max_length=6, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.BOOKED
    )
    used_credit = models.BooleanField(default=False)
    is_late_cancel = models.BooleanField(default=False)

    class Meta:
        ordering = ["-session__starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "member"],
                condition=~models.Q(status="CANCELLED"),
                name="one_booking_per_member",
            ),
            models.UniqueConstraint(
                fields=["session", "spot_label"],
                condition=~models.Q(status="CANCELLED") & ~models.Q(spot_label=""),
                name="one_booking_per_spot",
            ),
        ]

    def __str__(self):
        return f"{self.member} in {self.session}"

    def cancel(self):
        """Cancel; a cancel after the cut-off is remembered as late."""
        self.is_late_cancel = not self.session.can_cancel_free()
        self.status = self.Status.CANCELLED
        self.save(update_fields=["status", "is_late_cancel", "updated_at"])

    def mark_attended(self):
        self.status = self.Status.ATTENDED
        self.save(update_fields=["status", "updated_at"])


class WaitlistEntry(TimeStampedModel):
    session = models.ForeignKey(
        ClassSession, on_delete=models.CASCADE, related_name="waitlist"
    )
    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="waitlist_entries",
    )
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["position"]
        verbose_name_plural = "waitlist entries"
        constraints = [
            models.UniqueConstraint(
                fields=["session", "member"], name="one_waitlist_entry"
            )
        ]

    def __str__(self):
        return f"{self.member}, place {self.position} for {self.session}"

    def promote(self, spot_label="", used_credit=False):
        """Turn this entry into a booking."""
        booking = ClassBooking.objects.create(
            session=self.session,
            member=self.member,
            spot_label=spot_label,
            used_credit=used_credit,
        )
        self.delete()
        return booking


class OnDemandVideo(TimeStampedModel):
    class Level(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate"
        ADVANCED = "ADVANCED", "Advanced"

    title = models.CharField(max_length=120)
    class_type = models.ForeignKey(
        ClassType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="videos",
    )
    trainer = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="videos",
    )
    video_url = models.URLField()
    duration_minutes = models.PositiveSmallIntegerField()
    level = models.CharField(
        max_length=15, choices=Level.choices, default=Level.BEGINNER
    )
    equipment = models.CharField(max_length=80, blank=True)
    thumbnail = models.ImageField(upload_to="videos/", blank=True)
    is_premium = models.BooleanField("members only", default=False)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class FacilitySlot(TimeStampedModel):
    class FacilityType(models.TextChoices):
        SAUNA = "SAUNA", "Sauna"
        STEAM = "STEAM", "Steam room"
        ICE_BATH = "ICE_BATH", "Ice bath"
        MASSAGE = "MASSAGE", "Massage chair"

    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="facility_slots"
    )
    facility_type = models.CharField(max_length=10, choices=FacilityType.choices)
    starts_at = models.DateTimeField(db_index=True)
    capacity = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1)]
    )

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "facility_type", "starts_at"],
                name="one_facility_slot",
            )
        ]

    def __str__(self):
        when = timezone.localtime(self.starts_at)
        return (
            f"{self.get_facility_type_display()}, {self.branch}, {when:%d %b %I:%M %p}"
        )

    def spots_left(self):
        taken = self.bookings.filter(status=FacilityBooking.Status.BOOKED).count()
        return max(0, self.capacity - taken)


class FacilityBooking(TimeStampedModel):
    class Status(models.TextChoices):
        BOOKED = "BOOKED", "Booked"
        CANCELLED = "CANCELLED", "Cancelled"

    slot = models.ForeignKey(
        FacilitySlot, on_delete=models.CASCADE, related_name="bookings"
    )
    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="facility_bookings",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.BOOKED
    )

    class Meta:
        ordering = ["-slot__starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["slot", "member"],
                condition=models.Q(status="BOOKED"),
                name="one_facility_booking",
            )
        ]

    def __str__(self):
        return f"{self.member}: {self.slot}"
