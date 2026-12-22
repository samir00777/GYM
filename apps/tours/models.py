import secrets

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel


def new_reference_code():
    return "TOUR-" + secrets.token_hex(5).upper()


class TourSlot(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="tour_slots"
    )
    starts_at = models.DateTimeField(db_index=True)
    capacity = models.PositiveSmallIntegerField(
        default=4, validators=[MinValueValidator(1)]
    )
    guide = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="guided_tours",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "starts_at"], name="one_tour_slot_per_time"
            )
        ]

    def __str__(self):
        return f"{self.branch}, {timezone.localtime(self.starts_at):%d %b %Y %I:%M %p}"

    def seats_left(self):
        taken = self.bookings.exclude(status=TourBooking.Status.CANCELLED).count()
        return max(0, self.capacity - taken)

    def is_bookable(self):
        return (
            self.is_active and self.starts_at > timezone.now() and self.seats_left() > 0
        )


class TourBooking(TimeStampedModel):
    class Status(models.TextChoices):
        BOOKED = "BOOKED", "Booked"
        CONFIRMED = "CONFIRMED", "Confirmed"
        COMPLETED = "COMPLETED", "Completed"
        NO_SHOW = "NO_SHOW", "No-show"
        CANCELLED = "CANCELLED", "Cancelled"

    slot = models.ForeignKey(
        TourSlot, on_delete=models.CASCADE, related_name="bookings"
    )
    enquiry = models.ForeignKey(
        "enquiries.Enquiry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tour_bookings",
    )
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=15)
    email = models.EmailField()
    reference_code = models.CharField(
        max_length=20, unique=True, default=new_reference_code, editable=False
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.BOOKED
    )
    notes = models.TextField(max_length=500, blank=True)
    day_reminder_sent = models.BooleanField(default=False, editable=False)
    hours_reminder_sent = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["-slot__starts_at"]

    def __str__(self):
        return f"{self.reference_code}, {self.name}"

    def confirm(self):
        self.status = self.Status.CONFIRMED
        self.save(update_fields=["status", "updated_at"])

    def cancel(self):
        self.status = self.Status.CANCELLED
        self.save(update_fields=["status", "updated_at"])

    def mark_completed(self):
        self.status = self.Status.COMPLETED
        self.save(update_fields=["status", "updated_at"])
        if self.enquiry:
            self.enquiry.mark_contacted()


class VirtualTour(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="virtual_tours"
    )
    title = models.CharField(max_length=100)
    media_url = models.URLField(help_text="YouTube, Vimeo or 360 photo link")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["branch", "order"]

    def __str__(self):
        return f"{self.title}, {self.branch}"


class TourFeedback(TimeStampedModel):
    booking = models.OneToOneField(
        TourBooking, on_delete=models.CASCADE, related_name="feedback"
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    liked = models.TextField(max_length=500, blank=True)
    concerns = models.TextField(max_length=500, blank=True)
    likely_to_join = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(10)],
        help_text="0 = not at all, 10 = certainly",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "tour feedback"

    def __str__(self):
        return f"{self.rating}/5 from {self.booking.name}"
