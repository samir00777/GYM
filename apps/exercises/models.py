import re
from urllib.parse import quote_plus

from django.conf import settings
from django.db import models
from django.db.models import Case, Count, When
from django.urls import reverse

from apps.core.models import TimeStampedModel


class MuscleGroup(TimeStampedModel):
    class Region(models.TextChoices):
        UPPER = "UPPER", "Upper body"
        CORE = "CORE", "Core"
        LOWER = "LOWER", "Lower body"

    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)
    body_region = models.CharField(max_length=10, choices=Region.choices)
    svg_id = models.CharField(
        max_length=40, blank=True, help_text="Shape on the body map"
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Muscle(TimeStampedModel):
    """One single muscle, or one head of it. Its slug names its shape on the body map.

    Programs, swaps and injuries work with the group; the map and the exercise pages
    show the exact muscle.
    """

    class Layer(models.TextChoices):
        OUTER = "OUTER", "Outer muscle"
        DEEP = "DEEP", "Deep muscle, under others"

    group = models.ForeignKey(
        MuscleGroup, on_delete=models.PROTECT, related_name="muscles"
    )
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)
    latin = models.CharField("anatomical name", max_length=80, blank=True)
    layer = models.CharField(max_length=10, choices=Layer.choices, default=Layer.OUTER)
    action = models.CharField("what it does", max_length=200, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    def is_deep(self):
        return self.layer == self.Layer.DEEP


class Equipment(TimeStampedModel):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)
    icon = models.CharField(max_length=8, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "equipment"

    def __str__(self):
        return self.name


class Exercise(TimeStampedModel):
    class Mechanics(models.TextChoices):
        COMPOUND = "COMPOUND", "Compound"
        ISOLATION = "ISOLATION", "Isolation"

    class Force(models.TextChoices):
        PUSH = "PUSH", "Push"
        PULL = "PULL", "Pull"
        STATIC = "STATIC", "Static"

    class Difficulty(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate"
        ADVANCED = "ADVANCED", "Advanced"

    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, unique=True)
    primary_muscle = models.ForeignKey(
        MuscleGroup, on_delete=models.PROTECT, related_name="exercises"
    )
    synergists = models.ManyToManyField(
        MuscleGroup, blank=True, related_name="helped_by"
    )
    stabilizers = models.ManyToManyField(
        MuscleGroup, blank=True, related_name="stabilized_by"
    )
    targets = models.ManyToManyField(
        Muscle,
        blank=True,
        related_name="exercises",
        help_text="The exact muscles that do most of the work",
    )
    assists = models.ManyToManyField(
        Muscle,
        blank=True,
        related_name="assisted",
        help_text="The exact muscles that help",
    )
    equipment = models.ManyToManyField(Equipment, blank=True, related_name="exercises")
    mechanics = models.CharField(
        max_length=10, choices=Mechanics.choices, default=Mechanics.COMPOUND
    )
    force = models.CharField(max_length=10, choices=Force.choices, default=Force.PUSH)
    difficulty = models.CharField(
        max_length=15, choices=Difficulty.choices, default=Difficulty.BEGINNER
    )
    instructions = models.TextField(help_text="One step per line")
    tips = models.TextField(blank=True)
    common_mistakes = models.TextField(blank=True)
    video_url = models.URLField(blank=True)
    gif = models.ImageField(upload_to="exercises/", blank=True)
    is_custom = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="custom_exercises",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("exercises:detail", args=[self.slug])

    def alternatives(self):
        """Library exercises for the same muscle group, the most similar moves first."""
        exact = models.Q(targets__in=self.targets.all())
        return (
            Exercise.objects.filter(primary_muscle=self.primary_muscle, is_custom=False)
            .exclude(pk=self.pk)
            .annotate(
                shared=Count("targets", filter=exact),
                same_joints=Case(When(mechanics=self.mechanics, then=0), default=1),
                same_force=Case(When(force=self.force, then=0), default=1),
            )
            .order_by("-shared", "same_joints", "same_force", "name")
            .select_related("primary_muscle")
            .prefetch_related("targets", "assists", "equipment")[:4]
        )

    def embed_url(self):
        """Embeddable player address for a YouTube or Vimeo link, else ''."""
        found = re.search(
            r"(?:youtube\.com/(?:watch\?v=|embed/|shorts/)|youtu\.be/)([\w-]{11})",
            self.video_url,
        )
        if found:
            return f"https://www.youtube-nocookie.com/embed/{found[1]}"
        found = re.search(r"vimeo\.com/(\d+)", self.video_url)
        return f"https://player.vimeo.com/video/{found[1]}" if found else ""

    def video_search_url(self):
        """Where to look for a demo when no video has been added."""
        return f"https://www.youtube.com/results?search_query={quote_plus(self.name + ' form')}"
