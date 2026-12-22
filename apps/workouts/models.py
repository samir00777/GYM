from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Sum
from django.utils import timezone

from apps.core.models import TimeStampedModel


class WorkoutSession(TimeStampedModel):
    class Mood(models.TextChoices):
        GREAT = "GREAT", "Great"
        GOOD = "GOOD", "Good"
        TIRED = "TIRED", "Tired"

    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="workout_sessions",
    )
    program_day = models.ForeignKey(
        "programs.ProgramDay",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workout_sessions",
    )
    title = models.CharField(max_length=100, default="Workout")
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=1000, blank=True)
    effort_points = models.PositiveIntegerField(default=0)
    mood = models.CharField(max_length=10, choices=Mood.choices, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.title}, {timezone.localtime(self.started_at):%d %b %Y}"

    def duration_minutes(self):
        return int(
            ((self.ended_at or timezone.now()) - self.started_at).total_seconds() // 60
        )

    def total_volume(self):
        """Kilos lifted, warm-up sets left out."""
        return self.sets.exclude(set_type=SetLog.SetType.WARM_UP).aggregate(
            total=Sum(F("weight_kg") * F("reps"))
        )["total"] or Decimal(0)

    def finish(self):
        """Close the workout once. Returns False if it was already closed."""
        if self.ended_at:
            return False
        self.ended_at = timezone.now()
        self.save()
        return True


class SetLog(TimeStampedModel):
    class SetType(models.TextChoices):
        WORKING = "WORKING", "Working"
        WARM_UP = "WARM_UP", "Warm-up"
        DROP = "DROP", "Drop set"
        FAILURE = "FAILURE", "To failure"

    session = models.ForeignKey(
        WorkoutSession, on_delete=models.CASCADE, related_name="sets"
    )
    exercise = models.ForeignKey(
        "exercises.Exercise", on_delete=models.PROTECT, related_name="set_logs"
    )
    set_number = models.PositiveSmallIntegerField(default=1)
    set_type = models.CharField(
        max_length=10, choices=SetType.choices, default=SetType.WORKING
    )
    weight_kg = models.DecimalField(
        max_digits=6, decimal_places=2, default=0, validators=[MinValueValidator(0)]
    )
    reps = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(500)]
    )
    rir = models.PositiveSmallIntegerField("RIR", null=True, blank=True)
    rpe = models.DecimalField(
        "RPE", max_digits=3, decimal_places=1, null=True, blank=True
    )
    is_pr = models.BooleanField("personal record", default=False)
    client_id = models.CharField(
        max_length=40,
        null=True,
        blank=True,
        unique=True,
        editable=False,
        help_text="Set on the phone, so a set synced twice is saved once",
    )

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.exercise}: {self.weight_kg} kg x {self.reps}"

    def volume(self):
        return self.weight_kg * self.reps

    def estimated_1rm(self):
        from .services import epley_1rm

        return epley_1rm(self.weight_kg, self.reps)


class PersonalRecord(TimeStampedModel):
    class RecordType(models.TextChoices):
        ONE_RM = "ONE_RM", "Estimated one-rep max"
        MAX_WEIGHT = "MAX_WEIGHT", "Heaviest weight"

    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="personal_records",
    )
    exercise = models.ForeignKey(
        "exercises.Exercise", on_delete=models.CASCADE, related_name="personal_records"
    )
    record_type = models.CharField(max_length=15, choices=RecordType.choices)
    value = models.DecimalField(max_digits=7, decimal_places=2)
    achieved_on = models.DateField(default=timezone.localdate)
    set_log = models.ForeignKey(
        SetLog, on_delete=models.SET_NULL, null=True, blank=True, related_name="records"
    )

    class Meta:
        ordering = ["-achieved_on", "-id"]

    def __str__(self):
        return f"{self.exercise} {self.get_record_type_display()}: {self.value} kg"


class RestTimerPreset(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="rest_presets"
    )
    exercise = models.ForeignKey(
        "exercises.Exercise",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="+",
    )
    seconds = models.PositiveSmallIntegerField(
        default=90, validators=[MinValueValidator(10), MaxValueValidator(900)]
    )

    class Meta:
        ordering = ["member"]
        constraints = [
            models.UniqueConstraint(
                fields=["member", "exercise"], name="one_rest_preset"
            )
        ]

    def __str__(self):
        return f"{self.exercise or 'All exercises'}: {self.seconds}s"
