from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel, private_storage


def cm_field():
    return models.DecimalField(
        max_digits=5,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(10), MaxValueValidator(300)],
    )


class BodyMeasurement(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="measurements"
    )
    date = models.DateField(default=timezone.localdate, db_index=True)
    weight_kg = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(20), MaxValueValidator(400)],
    )
    body_fat_percent = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(2), MaxValueValidator(75)],
    )
    chest_cm = cm_field()
    waist_cm = cm_field()
    hips_cm = cm_field()
    arm_cm = cm_field()
    thigh_cm = cm_field()

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(
                fields=["member", "date"], name="one_measurement_per_day"
            )
        ]

    def __str__(self):
        return f"{self.member}, {self.date}"

    def bmi(self):
        if not self.weight_kg or not self.member.height_cm:
            return None
        metres = Decimal(self.member.height_cm) / 100
        return round(Decimal(self.weight_kg) / (metres * metres), 1)


class ProgressPhoto(TimeStampedModel):
    class Pose(models.TextChoices):
        FRONT = "FRONT", "Front"
        SIDE = "SIDE", "Side"
        BACK = "BACK", "Back"

    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="progress_photos",
    )
    date = models.DateField(default=timezone.localdate)
    pose = models.CharField(max_length=10, choices=Pose.choices, default=Pose.FRONT)
    image = models.ImageField(upload_to="progress/", storage=private_storage)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.member}, {self.get_pose_display()}, {self.date}"


class Habit(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="habits"
    )
    name = models.CharField(max_length=60)
    target = models.DecimalField(
        max_digits=8, decimal_places=1, validators=[MinValueValidator(Decimal("0.1"))]
    )
    unit = models.CharField(max_length=20)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["member", "name"], name="one_habit_per_name"
            )
        ]

    def __str__(self):
        return f"{self.name}: {self.target} {self.unit}"


class HabitLog(TimeStampedModel):
    habit = models.ForeignKey(Habit, on_delete=models.CASCADE, related_name="logs")
    date = models.DateField(default=timezone.localdate, db_index=True)
    value = models.DecimalField(
        max_digits=8, decimal_places=1, default=0, validators=[MinValueValidator(0)]
    )

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(
                fields=["habit", "date"], name="one_habit_log_per_day"
            )
        ]

    def __str__(self):
        return f"{self.habit.name}, {self.date}: {self.value}"

    def is_met(self):
        return self.value >= self.habit.target


class StrengthStandard(TimeStampedModel):
    """One-rep max in kg that reaches each level, per lift, gender and bodyweight."""

    exercise = models.ForeignKey(
        "exercises.Exercise",
        on_delete=models.CASCADE,
        related_name="strength_standards",
    )
    gender = models.CharField(max_length=1, choices=[("F", "Female"), ("M", "Male")])
    bodyweight_kg = models.PositiveSmallIntegerField()
    beginner = models.PositiveSmallIntegerField()
    novice = models.PositiveSmallIntegerField()
    intermediate = models.PositiveSmallIntegerField()
    advanced = models.PositiveSmallIntegerField()
    elite = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["exercise", "gender", "bodyweight_kg"]
        constraints = [
            models.UniqueConstraint(
                fields=["exercise", "gender", "bodyweight_kg"],
                name="unique_strength_standard",
            )
        ]

    def __str__(self):
        return f"{self.exercise}, {self.get_gender_display()}, {self.bodyweight_kg} kg"

    def level_for(self, one_rep_max):
        """Name of the highest level reached; 'Untrained' below beginner."""
        for level in ("elite", "advanced", "intermediate", "novice", "beginner"):
            if one_rep_max >= getattr(self, level):
                return level.capitalize()
        return "Untrained"
