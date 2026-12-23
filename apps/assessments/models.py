from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel

PAIN = [MinValueValidator(0), MaxValueValidator(10)]


class FitnessAssessment(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="fitness_assessments",
    )
    assessor = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fitness_assessments",
    )
    date = models.DateField(default=timezone.localdate)
    resting_hr = models.PositiveSmallIntegerField(
        "resting heart rate", validators=[MinValueValidator(30), MaxValueValidator(150)]
    )
    blood_pressure = models.CharField(max_length=7, help_text="For example 120/80")
    pushups = models.PositiveSmallIntegerField(
        "push-ups", validators=[MaxValueValidator(300)]
    )
    plank_seconds = models.PositiveSmallIntegerField(
        validators=[MaxValueValidator(3600)]
    )
    sit_reach_cm = models.DecimalField(
        "sit and reach (cm)",
        max_digits=4,
        decimal_places=1,
        validators=[MinValueValidator(-30), MaxValueValidator(60)],
    )
    notes = models.TextField(max_length=1000, blank=True)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.member}, {self.date}"

    def fitness_score(self):
        """0 to 100: up to 25 points each for heart rate, push-ups, plank and reach."""

        def points(value, low, high):
            return max(0, min(25, (float(value) - low) * 25 / (high - low)))

        return round(
            points(-self.resting_hr, -100, -55)
            + points(self.pushups, 0, 40)
            + points(self.plank_seconds, 0, 120)
            + points(self.sit_reach_cm, -10, 25)
        )


class PostureAssessment(TimeStampedModel):
    class Method(models.TextChoices):
        CAMERA = "CAMERA", "Camera check"
        TRAINER = "TRAINER", "Checked by a trainer"
        MANUAL = "MANUAL", "Entered by hand"

    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="posture_assessments",
    )
    assessor = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posture_assessments",
    )
    date = models.DateField(default=timezone.localdate)
    method = models.CharField(
        max_length=10, choices=Method.choices, default=Method.CAMERA
    )
    head_forward_deg = models.DecimalField(max_digits=4, decimal_places=1)
    shoulder_tilt_deg = models.DecimalField(max_digits=4, decimal_places=1)
    pelvic_tilt_deg = models.DecimalField(max_digits=4, decimal_places=1)
    knee_valgus_deg = models.DecimalField(max_digits=4, decimal_places=1)
    findings = models.JSONField(default=list, blank=True)
    recommendations = models.TextField(blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.member}, {self.date}"

    def issues(self):
        """Findings that are outside the normal range."""
        return [finding for finding in self.findings if finding.get("level") != "ok"]

    def severity(self):
        levels = [finding["level"] for finding in self.issues()]
        if "marked" in levels:
            return "Marked"
        return "Mild" if levels else "Good"


class InjuryRecord(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="injuries"
    )
    muscle_group = models.ForeignKey(
        "exercises.MuscleGroup", on_delete=models.PROTECT, related_name="injuries"
    )
    description = models.TextField(max_length=500, blank=True)
    pain_level = models.PositiveSmallIntegerField(validators=PAIN)
    started_on = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField(default=True)
    cleared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cleared_injuries",
    )

    class Meta:
        ordering = ["-is_active", "-started_on"]

    def __str__(self):
        return f"{self.muscle_group}, pain {self.pain_level}/10"

    def resolve(self, user=None):
        self.is_active = False
        self.cleared_by = user
        self.save(update_fields=["is_active", "cleared_by", "updated_at"])


class RehabPlan(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="rehab_plans"
    )
    injury = models.ForeignKey(
        InjuryRecord, on_delete=models.CASCADE, related_name="rehab_plans"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    start_date = models.DateField(default=timezone.localdate)
    weeks = models.PositiveSmallIntegerField(
        default=4, validators=[MinValueValidator(1), MaxValueValidator(26)]
    )
    notes = models.TextField(max_length=1000, blank=True)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return f"Rehab for {self.injury.muscle_group}, {self.member}"

    def progress_percent(self):
        days = (timezone.localdate() - self.start_date).days
        return max(0, min(100, round(days * 100 / (self.weeks * 7))))


class RehabExercise(TimeStampedModel):
    plan = models.ForeignKey(
        RehabPlan, on_delete=models.CASCADE, related_name="exercises"
    )
    exercise = models.ForeignKey(
        "exercises.Exercise", on_delete=models.PROTECT, related_name="rehab_uses"
    )
    sets = models.PositiveSmallIntegerField(default=2)
    reps = models.CharField(max_length=20, default="10")
    times_per_week = models.PositiveSmallIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(14)]
    )
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.exercise} {self.sets} x {self.reps}"


class PainCheckIn(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="pain_checkins"
    )
    injury = models.ForeignKey(
        InjuryRecord, on_delete=models.CASCADE, related_name="pain_checkins"
    )
    date = models.DateField(default=timezone.localdate)
    pain_level = models.PositiveSmallIntegerField(validators=PAIN)
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "pain check-in"

    def __str__(self):
        return f"{self.injury.muscle_group}, {self.pain_level}/10 on {self.date}"
