from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TimeStampedModel


class ProgramCategory(TimeStampedModel):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "program categories"

    def __str__(self):
        return self.name


class Program(TimeStampedModel):
    class Goal(models.TextChoices):
        LOSE_FAT = "LOSE_FAT", "Lose fat"
        BUILD_MUSCLE = "BUILD_MUSCLE", "Build muscle"
        GAIN_STRENGTH = "GAIN_STRENGTH", "Gain strength"
        GET_FIT = "GET_FIT", "Get fit"

    class Level(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate"
        ADVANCED = "ADVANCED", "Advanced"

    class EquipmentLevel(models.TextChoices):
        FULL_GYM = "FULL_GYM", "Full gym"
        HOME = "HOME", "Home gym"
        DUMBBELLS = "DUMBBELLS", "Dumbbells only"
        BODYWEIGHT = "BODYWEIGHT", "Bodyweight"

    class GenderFocus(models.TextChoices):
        ALL = "ALL", "Everyone"
        WOMEN = "WOMEN", "Women"
        MEN = "MEN", "Men"

    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    category = models.ForeignKey(
        ProgramCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="programs",
    )
    goal = models.CharField(max_length=20, choices=Goal.choices)
    level = models.CharField(max_length=20, choices=Level.choices)
    days_per_week = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(7)]
    )
    duration_weeks = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(52)]
    )
    minutes_per_session = models.PositiveSmallIntegerField(default=60)
    equipment = models.CharField(
        max_length=15, choices=EquipmentLevel.choices, default=EquipmentLevel.FULL_GYM
    )
    gender_focus = models.CharField(
        max_length=10, choices=GenderFocus.choices, default=GenderFocus.ALL
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="programs",
    )
    summary = models.TextField()
    cover = models.ImageField(upload_to="programs/", blank=True)
    is_premium = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)
    generated_for = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="generated_programs",
        help_text="Set for programs the generator built for one member",
    )

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("programs:detail", args=[self.slug])

    def total_workouts(self):
        return self.days_per_week * self.duration_weeks

    def weekly_minutes(self):
        return self.days_per_week * self.minutes_per_session


class ProgramWeek(TimeStampedModel):
    program = models.ForeignKey(Program, on_delete=models.CASCADE, related_name="weeks")
    week_number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    focus = models.CharField(max_length=100, blank=True)
    is_deload = models.BooleanField(default=False)

    class Meta:
        ordering = ["week_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "week_number"], name="unique_program_week"
            )
        ]

    def __str__(self):
        return f"{self.program}, week {self.week_number}"


class ProgramDay(TimeStampedModel):
    week = models.ForeignKey(ProgramWeek, on_delete=models.CASCADE, related_name="days")
    day_number = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(7)]
    )
    title = models.CharField(max_length=100)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["day_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["week", "day_number"], name="unique_program_day"
            )
        ]

    def __str__(self):
        return f"Day {self.day_number}: {self.title}"


class ProgramExercise(TimeStampedModel):
    day = models.ForeignKey(
        ProgramDay, on_delete=models.CASCADE, related_name="exercises"
    )
    exercise = models.ForeignKey(
        "exercises.Exercise", on_delete=models.PROTECT, related_name="program_uses"
    )
    order = models.PositiveSmallIntegerField(default=1)
    sets = models.PositiveSmallIntegerField(default=3)
    reps = models.CharField(
        max_length=20, default="8-12", help_text="For example 8-12 or 45s"
    )
    target_rir = models.PositiveSmallIntegerField(
        "target RIR", null=True, blank=True, validators=[MaxValueValidator(5)]
    )
    rest_seconds = models.PositiveSmallIntegerField(default=90)
    tempo = models.CharField(max_length=10, blank=True, help_text="For example 3-1-1")
    scaled_alternative = models.ForeignKey(
        "exercises.Exercise",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.exercise} {self.sets} x {self.reps}"


class ProgramEnrollment(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="enrollments"
    )
    program = models.ForeignKey(
        Program, on_delete=models.CASCADE, related_name="enrollments"
    )
    start_date = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_active", "-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["member"],
                condition=models.Q(is_active=True),
                name="one_active_enrollment",
            )
        ]

    def __str__(self):
        return f"{self.member} on {self.program}"

    def current_week(self):
        """Week number today: 0 before the start, capped at the last week."""
        days = (timezone.localdate() - self.start_date).days
        if days < 0:
            return 0
        return min(days // 7 + 1, self.program.duration_weeks)

    def today_workout(self):
        """Today's ProgramDay, or None on a rest day or outside the program."""
        days = (timezone.localdate() - self.start_date).days
        if days < 0 or days >= self.program.duration_weeks * 7:
            return None
        # Spread the training days across the week: 3 days -> days 1, 3 and 5.
        per_week = self.program.days_per_week
        positions = [i * 7 // per_week for i in range(per_week)]
        if days % 7 not in positions:
            return None
        return ProgramDay.objects.filter(
            week__program=self.program,
            week__week_number=days // 7 + 1,
            day_number=positions.index(days % 7) + 1,
        ).first()

    def progress_percent(self):
        days = (timezone.localdate() - self.start_date).days
        return max(0, min(100, round(days * 100 / (self.program.duration_weeks * 7))))


class DailyWorkout(TimeStampedModel):
    class ScoreType(models.TextChoices):
        TIME = "TIME", "Time (lower is better)"
        REPS = "REPS", "Reps or rounds"
        WEIGHT = "WEIGHT", "Weight in kg"

    date = models.DateField(unique=True)
    title = models.CharField(max_length=100)
    rx_version = models.TextField("Rx version")
    scaled_version = models.TextField(blank=True)
    time_cap = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Minutes"
    )
    score_type = models.CharField(
        max_length=10, choices=ScoreType.choices, default=ScoreType.REPS
    )

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.date:%d %b %Y}: {self.title}"

    def get_absolute_url(self):
        return f"{reverse('programs:wod')}?date={self.date.isoformat()}"


class WODScore(TimeStampedModel):
    daily_workout = models.ForeignKey(
        DailyWorkout, on_delete=models.CASCADE, related_name="scores"
    )
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="wod_scores"
    )
    score = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="Seconds for time, otherwise reps or kg",
    )
    is_rx = models.BooleanField("done as Rx", default=True)
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-is_rx", "-score"]
        verbose_name = "WOD score"
        constraints = [
            models.UniqueConstraint(
                fields=["daily_workout", "member"], name="one_wod_score"
            )
        ]

    def __str__(self):
        return f"{self.member}: {self.score}"
