from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TimeStampedModel, private_storage

WEEKDAYS = [
    (0, "Monday"),
    (1, "Tuesday"),
    (2, "Wednesday"),
    (3, "Thursday"),
    (4, "Friday"),
    (5, "Saturday"),
    (6, "Sunday"),
]


class Specialization(TimeStampedModel):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)
    icon = models.CharField(max_length=8, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class TrainerProfile(TimeStampedModel):
    class Level(models.TextChoices):
        COACH = "COACH", "Coach"
        SENIOR = "SENIOR", "Senior"
        MASTER = "MASTER", "Master"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trainer_profile",
    )
    slug = models.SlugField(max_length=120, unique=True)
    bio = models.TextField(blank=True)
    branch = models.ForeignKey(
        "core.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="trainers",
    )
    specializations = models.ManyToManyField(
        Specialization, blank=True, related_name="trainers"
    )
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.COACH)
    years_experience = models.PositiveSmallIntegerField(default=0)
    hourly_rate = models.DecimalField(
        max_digits=8, decimal_places=2, default=0, validators=[MinValueValidator(0)]
    )
    languages = models.CharField(
        max_length=120, default="English", help_text="Separate languages with commas"
    )
    gender = models.CharField(
        max_length=1,
        choices=[("F", "Female"), ("M", "Male"), ("O", "Other")],
        blank=True,
    )
    intro_video_url = models.URLField(blank=True)
    is_accepting_clients = models.BooleanField(default=True)
    rating_avg = models.DecimalField(
        max_digits=3, decimal_places=2, default=0, editable=False
    )
    rating_count = models.PositiveIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["-rating_avg", "user__first_name"]

    def __str__(self):
        return str(self.user)

    def get_absolute_url(self):
        return reverse("trainers:detail", args=[self.slug])

    def update_rating(self):
        result = self.reviews.filter(is_approved=True).aggregate(
            average=Avg("rating"), total=Count("id")
        )
        self.rating_avg = round(result["average"] or 0, 2)
        self.rating_count = result["total"]
        self.save(update_fields=["rating_avg", "rating_count", "updated_at"])

    def upcoming_sessions(self):
        return self.pt_sessions.filter(
            starts_at__gte=timezone.now(), status__in=["REQUESTED", "CONFIRMED"]
        ).order_by("starts_at")

    def active_clients_count(self):
        return (
            self.client_assignments.filter(is_active=True)
            .values("member")
            .distinct()
            .count()
        )


class Certification(TimeStampedModel):
    trainer = models.ForeignKey(
        TrainerProfile, on_delete=models.CASCADE, related_name="certifications"
    )
    title = models.CharField(max_length=120)
    issuer = models.CharField(max_length=120)
    year = models.PositiveSmallIntegerField()
    document = models.FileField(
        upload_to="certificates/", storage=private_storage, blank=True
    )

    class Meta:
        ordering = ["-year"]

    def __str__(self):
        return f"{self.title}, {self.issuer}"


class TrainerAvailability(TimeStampedModel):
    trainer = models.ForeignKey(
        TrainerProfile, on_delete=models.CASCADE, related_name="availability"
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="trainer_availability"
    )
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ["weekday", "start_time"]
        verbose_name_plural = "trainer availability"

    def __str__(self):
        return f"{self.get_weekday_display()} {self.start_time:%H:%M}-{self.end_time:%H:%M}"

    def overlaps(self):
        """True when this trainer already has a slot that crosses this one."""
        return (
            TrainerAvailability.objects.filter(
                trainer=self.trainer,
                weekday=self.weekday,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time,
            )
            .exclude(pk=self.pk)
            .exists()
        )


class TrainerReview(TimeStampedModel):
    trainer = models.ForeignKey(
        TrainerProfile, on_delete=models.CASCADE, related_name="reviews"
    )
    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="trainer_reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(max_length=1000, blank=True)
    is_approved = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["trainer", "member"], name="one_review_per_trainer"
            )
        ]

    def __str__(self):
        return f"{self.rating}/5 for {self.trainer}"
